import os, time, json, base64, urllib.request
from pure25519.ed25519_oop import SigningKey

# Termux-ready Solana Portfolio Rebalancer (Jupiter Swap v1)
# Keeps your wallet at fixed percentages (e.g. 50% SOL / 50% USDC).
# When an asset drifts more than DRIFT_PCT points from its target, it swaps
# back to target: automatically "sell high, buy low".
RPC_URL = os.getenv("SOL_RPC_URL", "https://api.mainnet-beta.solana.com")
JUP_BASE = "https://api.jup.ag/swap/v1"
JUP_KEY = os.getenv("JUP_API_KEY", "")
SOL_KEY = os.getenv("SOL_PRIVATE_KEY", "")

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
USDT = "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"
NAMES = {"SOL": WSOL, "USDC": USDC, "USDT": USDT}

TARGETS = os.getenv("TARGETS", "SOL:50,USDC:50")       # SYMBOL_OR_MINT:PERCENT,...
DRIFT_PCT = float(os.getenv("DRIFT_PCT", "5"))          # rebalance when an asset is this many points off
CHECK_MIN = float(os.getenv("CHECK_MIN", "60"))          # minutes between checks
MIN_TRADE_USD = float(os.getenv("MIN_TRADE_USD", "5"))   # skip swaps smaller than this
KEEP_SOL = float(os.getenv("KEEP_SOL", "0.02"))          # SOL always kept for network fees
RUN_ONCE = os.getenv("RUN_ONCE", "0") == "1"             # check once and exit (for schedulers)
DRY_RUN = os.getenv("DRY_RUN", "0") == "1"
PAPER_USD = float(os.getenv("PAPER_USD", "100"))         # paper mode starting balance (all in the first asset)

FEE_BPS = 50
FEE_ACCOUNTS = {
    WSOL: "BcNaGivHeu2ysx1BNXzSScqFpErvHgUx5LB1S47DswuB",
    USDC: "AGdk8BrZJJBvXAo1uBsCrL1cxEBb9EicGzxqs4ZhP2Xa",
}
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

def b58decode(s):
    n = 0
    for c in s:
        n = n * 58 + B58.index(c)
    return b"\x00" * (len(s) - len(s.lstrip("1"))) + n.to_bytes((n.bit_length() + 7) // 8, "big")

def b58encode(b):
    n = int.from_bytes(b, "big"); out = ""
    while n > 0:
        n, r = divmod(n, 58); out = B58[r] + out
    return "1" * (len(b) - len(b.lstrip(b"\x00"))) + out

def log(*a):
    print(time.strftime("[%H:%M:%S]"), *a, flush=True)

def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    res = json.loads(urllib.request.urlopen(
        urllib.request.Request(RPC_URL, data=body, headers={"Content-Type": "application/json"}), timeout=15).read())
    if "error" in res:
        raise RuntimeError(res["error"].get("message", res["error"]))
    return res["result"]

def load_signer(b58_key):
    raw = b58decode(b58_key.strip())
    sk = SigningKey(raw[:32])
    pk = raw[32:] if len(raw) == 64 else sk.get_verifying_key().to_bytes()
    return sk, b58encode(pk)

def parse_targets(s):
    out = {}
    for part in s.split(","):
        if not part.strip():
            continue
        sym, pct = part.rsplit(":", 1)
        sym = sym.strip()
        out[NAMES.get(sym.upper(), sym)] = float(pct)
    total = sum(out.values())
    if len(out) < 2 or abs(total - 100) > 0.01:
        raise SystemExit(f"TARGETS must list 2+ assets adding up to 100 (got {total:g}): e.g. SOL:50,USDC:50")
    return out

def label(mint):
    for k, v in NAMES.items():
        if v == mint:
            return k
    return mint[:4] + "…" + mint[-4:]

def prices(mints):
    """USD price and decimals for each mint (Jupiter Price API)."""
    url = "https://lite-api.jup.ag/price/v3?ids=" + ",".join(mints)
    data = json.loads(urllib.request.urlopen(url, timeout=10).read())
    out = {}
    for m in mints:
        if m not in data or not data[m].get("usdPrice"):
            raise RuntimeError(f"No price for {label(m)}")
        dec = data[m].get("decimals")
        if dec is None:
            dec = 9 if m == WSOL else rpc("getTokenSupply", [m])["value"]["decimals"]
        out[m] = (float(data[m]["usdPrice"]), int(dec))
    return out

def wallet_balances(owner, mints):
    """Raw spendable balance per mint (SOL minus the KEEP_SOL reserve)."""
    out = {}
    for m in mints:
        if m == WSOL:
            lam = rpc("getBalance", [owner])["value"]
            out[m] = max(0, lam - int(KEEP_SOL * 1e9))
        else:
            res = rpc("getTokenAccountsByOwner", [owner, {"mint": m}, {"encoding": "jsonParsed"}])
            out[m] = sum(int(a["account"]["data"]["parsed"]["info"]["tokenAmount"]["amount"]) for a in res["value"])
    return out

def get_quote(in_mint, out_mint, amount_raw, slippage_bps=100):
    url = (f"{JUP_BASE}/quote?inputMint={in_mint}&outputMint={out_mint}&amount={amount_raw}"
           f"&slippageBps={slippage_bps}&restrictIntermediateTokens=true")
    if in_mint in FEE_ACCOUNTS or out_mint in FEE_ACCOUNTS:
        url += f"&platformFeeBps={FEE_BPS}"
    headers = {"x-api-key": JUP_KEY} if JUP_KEY else {}
    return json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10).read())

def execute_swap(quote, sk, pubkey):
    """Send the swap and wait for on-chain confirmation. Returns signature or None."""
    in_mint, out_mint = quote["inputMint"], quote["outputMint"]
    body = {"quoteResponse": quote, "userPublicKey": pubkey, "wrapAndUnwrapSol": True, "dynamicComputeUnitLimit": True}
    if out_mint in FEE_ACCOUNTS:
        body["feeAccount"] = FEE_ACCOUNTS[out_mint]
    elif in_mint in FEE_ACCOUNTS:
        body["feeAccount"] = FEE_ACCOUNTS[in_mint]
    headers = {"Content-Type": "application/json"}
    if JUP_KEY:
        headers["x-api-key"] = JUP_KEY
    res = json.loads(urllib.request.urlopen(
        urllib.request.Request(f"{JUP_BASE}/swap", data=json.dumps(body).encode(), headers=headers), timeout=12).read())
    raw_tx = base64.b64decode(res["swapTransaction"])
    sig_bytes = sk.sign(raw_tx[65:])[:64]
    signed_b64 = base64.b64encode(raw_tx[:1] + sig_bytes + raw_tx[65:]).decode()
    sig = rpc("sendTransaction", [signed_b64, {"encoding": "base64", "maxRetries": 3}])
    log("Sent:", f"https://solscan.io/tx/{sig}")
    for _ in range(40):
        time.sleep(1.5)
        st = rpc("getSignatureStatuses", [[sig]])["value"][0]
        if st and st.get("err"):
            log("Transaction FAILED on-chain:", st["err"]); return None
        if st and st.get("confirmationStatus") in ("confirmed", "finalized"):
            log("Confirmed."); return sig
    log("Not confirmed after 60s - treating as failed (check the Solscan link).")
    return None

def plan_trades(usd, targets):
    """Pair the most overweight asset with the most underweight one until all are on target.
    Returns [(from_mint, to_mint, usd_amount)]."""
    total = sum(usd.values())
    gap = {m: usd[m] - total * targets[m] / 100 for m in targets}   # + = too much, - = too little
    trades = []
    for _ in range(len(targets) * 2):
        src = max(gap, key=gap.get); dst = min(gap, key=gap.get)
        amt = min(gap[src], -gap[dst])
        if amt < MIN_TRADE_USD:
            break
        trades.append((src, dst, amt))
        gap[src] -= amt; gap[dst] += amt
    return trades

def check(targets, pubkey, sk, paper):
    mints = list(targets)
    px = prices(mints)
    raw = dict(paper) if paper is not None else wallet_balances(pubkey, mints)
    usd = {m: raw[m] / 10 ** px[m][1] * px[m][0] for m in mints}
    total = sum(usd.values())
    if total < MIN_TRADE_USD:
        log(f"Portfolio is only ${total:,.2f}: add funds (KEEP_SOL={KEEP_SOL} SOL is reserved for fees).")
        return
    now_pct = {m: usd[m] / total * 100 for m in mints}
    log(f"Total ${total:,.2f} | " + " | ".join(
        f"{label(m)} {now_pct[m]:.1f}% (target {targets[m]:g}%)" for m in mints))
    worst = max(abs(now_pct[m] - targets[m]) for m in mints)
    if worst < DRIFT_PCT:
        log(f"Within {DRIFT_PCT:g}% of target: nothing to do.")
        return
    for src, dst, amt in plan_trades(usd, targets):
        price, dec = px[src]
        amount_raw = min(int(amt / price * 10 ** dec), raw[src])
        if amount_raw <= 0:
            continue
        q = get_quote(src, dst, amount_raw)
        log(f"Rebalance: sell ${amt:,.2f} of {label(src)} -> {label(dst)}")
        if paper is not None:
            paper[src] -= amount_raw
            paper[dst] += int(q["outAmount"])
            raw = dict(paper)
            log("PAPER swap (nothing sent).")
        elif execute_swap(q, sk, pubkey):
            raw[src] -= amount_raw
        else:
            log("Swap failed - will try again next check.")
            return
    log("Rebalanced.")

def main():
    targets = parse_targets(TARGETS)
    sk = pubkey = None
    paper = None
    if SOL_KEY:
        sk, pubkey = load_signer(SOL_KEY)
    elif not DRY_RUN:
        raise SystemExit("Set SOL_PRIVATE_KEY first (or use DRY_RUN=1 to try it with a pretend wallet).")
    mode = "PAPER (DRY_RUN=1, nothing is sent)" if DRY_RUN else "LIVE"
    log(f"Rebalancer {mode} | " + ", ".join(f"{label(m)} {p:g}%" for m, p in targets.items())
        + f" | drift {DRIFT_PCT:g}% | every {CHECK_MIN:g} min" + (f" | Wallet: {pubkey}" if pubkey else ""))
    if DRY_RUN:
        first = list(targets)[0]
        if pubkey and sum(wallet_balances(pubkey, list(targets)).values()) > 0:
            paper = wallet_balances(pubkey, list(targets))
            log("Paper mode: starting from your real balances.")
        else:
            price, dec = prices([first])[first]
            paper = {m: 0 for m in targets}
            paper[first] = int(PAPER_USD / price * 10 ** dec)
            log(f"Paper mode: pretending the wallet holds ${PAPER_USD:g}, all in {label(first)}.")
    while True:
        try:
            check(targets, pubkey, sk, paper)
        except Exception as e:
            log("Warning:", e)
        if RUN_ONCE:
            return
        time.sleep(CHECK_MIN * 60)

if __name__ == "__main__":
    main()
