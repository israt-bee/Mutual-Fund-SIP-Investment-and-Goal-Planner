 # SIP Goal Planner

A desktop app for planning and tracking mutual fund SIPs (Systematic Investment Plans) against financial goals. Built with Python, Tkinter, pandas and matplotlib. All data is stored locally in CSV files, so there is no database, account or internet connection required.

## Screenshots

![Goals Dashboard](images/dashboard.png)
*Goals Dashboard: totals, goal progress, upcoming contributions and recent transactions.*

![Growth Charts](images/growth-charts.png)
*Growth Charts: contribution vs. market value, fund allocation, and growth over time.*

![SIP Planner](images/sip-planner.png)
*SIP Planner: create and manage plans.*

![NAV & Purchases](images/nav-and-purchases.png)
*NAV & Purchases: NAV history, purchase records and unit accumulation.*

## Features

- **Goals Dashboard**: total contributions, current market value, unrealized gain/loss, active goal count, per-goal progress bars with remaining target gap, upcoming SIP dates, and recent transactions.
- **SIP Planner**: create, update, pause/resume and delete SIP plans with Monthly, Weekly or Quarterly frequency. The next contribution date is calculated automatically, and a plan's monthly-equivalent total is shown for all active plans.
- **NAV & Purchases**:
  - Manage fund NAV history (add, edit, delete, search, bulk import from CSV).
  - Record purchases manually, with units calculated as `amount / NAV` (uses the latest earlier NAV if there is no exact-date record).
  - Auto-generate historical SIP purchases from stored NAV records.
  - Per-plan unit accumulation table with cumulative units, cumulative invested amount and value at the latest NAV.
- **Growth Charts**: line chart (invested vs. value over time), bar chart (contribution vs. market value), and pie chart (fund allocation), filterable by plan.
- **Export**: save a plain-text goal progress report from the dashboard.
- **Sample data**: on first run, the app creates demo NAV history and three example plans so you can explore immediately.

## Requirements

- Python 3.8 or newer
- Tkinter (bundled with most Python installers; on some Linux distros install `python3-tk`)
- Python packages: `pandas`, `matplotlib`

## Installation

```bash
git clone https://github.com/<your-username>/<your-repo>.git
cd <your-repo>
pip install pandas matplotlib
```

On Debian/Ubuntu, if Tkinter is missing:

```bash
sudo apt install python3-tk
```

## Usage

```bash
python mutual_fund_sip_planner.py
```

A `data/` folder is created next to the script on first launch.

### Typical workflow

1. Open **NAV & Purchases** and add or import NAV records for your funds.
2. Open **SIP Planner** and create a plan (name, goal, fund, amount, start date, frequency, target amount).
3. Choose to generate historical purchases when prompted, or use **Generate purchases** later after adding more NAV data.
4. Track progress on the **Goals Dashboard** and **Growth Charts**.

## NAV CSV import format

The import file must contain the columns `fund`, `date` and `nav`. Dates use `YYYY-MM-DD`. Duplicate fund/date pairs and invalid rows are skipped.

```csv
fund,date,nav
Alpha Equity Fund,2026-01-01,100.0000
Alpha Equity Fund,2026-02-01,101.2500
```

## Data storage

All records live in the `data/` folder as CSV files:

| File | Contents |
| --- | --- |
| `plans.csv` | SIP plans: name, goal, fund, amount, start date, frequency, next date, target, status |
| `nav.csv` | Fund NAV history: fund, date, NAV |
| `purchases.csv` | Purchase transactions: transaction ID, plan, fund, date, amount, NAV, units |

To reset the app, close it and delete the `data/` folder. Back up this folder to keep your records.

## How calculations work

- **Units purchased** = investment amount / NAV
- **Market value** = total units x latest NAV
- **Gain / loss** = market value - total contributions
- **Target gap** = max(target - market value, 0)
- **Goal progress** = market value / target x 100

## Notes

- The currency symbol is set to the Bangladeshi taka (৳) and chart labels use BDT. Change the `CUR` constant near the top of the script to use another currency.
- The UI font is Segoe UI; on systems without it, Tkinter falls back to a default font.
- Deleting a plan also deletes its purchase records.
- Sample NAV figures are randomly generated for demonstration and do not reflect real fund prices.

## Disclaimer

This tool is for personal planning and tracking only. It is not financial advice, and results depend entirely on the NAV data you provide.

## License

Add your license here (for example, MIT) and include a `LICENSE` file in the repository.
