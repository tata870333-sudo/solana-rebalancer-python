# Solana Portfolio Rebalancer Bot (Python, runs on Android Termux)

**Keep your Solana wallet at fixed percentages, automatically.** Set a target like 50% SOL / 50% USDC. When prices move and one side drifts too far, the bot swaps it back to target: it sells some of what went up and buys what went down. One Python file, best execution via [Jupiter](https://jup.ag), runs on your phone with Termux or on a VPS.

- ✅ Any mix of 2+ tokens: `SOL:50,USDC:50`, `SOL:60,JUP:20,USDC:20`, ...
- ✅ Only trades when drift passes your threshold (`DRIFT_PCT`), so no over-trading
- ✅ Always keeps a little SOL for network fees (`KEEP_SOL`)
- ✅ Paper mode with a pretend $100 wallet: test risk-free, no key needed
- ✅ `RUN_ONCE=1` for cron / `termux-job-scheduler`
- ✅ Pure Python: **no Rust, no solders, no compiling**

## ⚡ Fastest install (one command)

```bash
pip install solana-termux-bots
```

Then run **`sol-rebalancer`** with the settings below. It's also on [PyPI](https://pypi.org/project/solana-termux-bots/).

## 📱 Install from source (Android Termux or any Linux)

```bash
pkg install python git -y
pip install pure25519
git clone https://github.com/tata870333-sudo/solana-rebalancer-python
cd solana-rebalancer-python
```

## ▶️ Run

**Try it first (paper mode, no wallet needed):**

```bash
DRY_RUN=1 TARGETS="SOL:50,USDC:50" python3 rebalancer.py
```

**Live:**

```bash
read -rsp "Private key (hidden): " SOL_PRIVATE_KEY && export SOL_PRIVATE_KEY   # never type the key into a command
read -rsp "Jupiter API key (hidden): " JUP_API_KEY && export JUP_API_KEY
export TARGETS="SOL:50,USDC:50"
export DRIFT_PCT=5 CHECK_MIN=60
python3 rebalancer.py
```

| Setting | Default | Meaning |
|---|---|---|
| `TARGETS` | `SOL:50,USDC:50` | `SYMBOL_OR_MINT:PERCENT` pairs adding up to 100 (SOL, USDC, USDT by name; anything else by mint address) |
| `DRIFT_PCT` | `5` | Rebalance when any asset is this many percentage points off target |
| `CHECK_MIN` | `60` | Minutes between checks |
| `MIN_TRADE_USD` | `5` | Skip swaps smaller than this |
| `KEEP_SOL` | `0.02` | SOL always left in the wallet for network fees |
| `RUN_ONCE` | `0` | `1` = check once and exit (for schedulers) |
| `DRY_RUN` | `0` | `1` = paper mode: real prices, no transactions sent |
| `PAPER_USD` | `100` | Pretend starting balance in paper mode (all in the first asset) |
| `SOL_RPC_URL` | public mainnet | A free Helius/QuickNode URL is more reliable |

Keep it running after you close Termux: `pkg install tmux`, run `tmux`, start the bot, then press `Ctrl+B` then `D`.

## ⚠️ Read before running

- **Use a fresh wallet** with only what you can afford to lose. Your private key stays on your device and is only used to sign locally.
- Rebalancing does not guarantee profit: in a strong one-way trend it can underperform simply holding. This is not financial advice.
- Start small and watch it for a day.

## 💸 Fee transparency

Swaps routed through this bot include a **0.50% (50 bps) platform fee** on pairs involving SOL or USDC, collected on-chain by Jupiter. It supports continued development. You can see it in the code (`FEE_BPS`) and in every quote. Nothing else is charged.

## 🔗 More free Solana bots (same setup, all Termux-ready)

| Bot | What it does |
|---|---|
| [solana-auto-dca-python](https://github.com/tata870333-sudo/solana-auto-dca-python) | Buy any token on a schedule (dollar-cost averaging) |
| [solana-copy-trader-python](https://github.com/tata870333-sudo/solana-copy-trader-python) | Mirror a wallet's buys and sells automatically |
| [solana-dip-sniper-python](https://github.com/tata870333-sudo/solana-dip-sniper-python) | Buy dips, auto take-profit |
| [solana-trailing-stop-python](https://github.com/tata870333-sudo/solana-trailing-stop-python) | Trailing stop-loss: lock in gains automatically |
| [solana-whale-watch-python](https://github.com/tata870333-sudo/solana-whale-watch-python) | Whale alerts on your phone + optional auto-buy |
| [solana-rebalancer-python](https://github.com/tata870333-sudo/solana-rebalancer-python) | Keep your wallet at fixed % (e.g. 50% SOL / 50% USDC) |

Prefer tapping to typing? Swap in your browser: **https://web-rosy-five-czezijxz7z.vercel.app**

⭐ **If this saved you time, star the repo** so other Termux traders can find it.
