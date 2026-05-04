from flask import Flask, request, jsonify, render_template
import requests
from datetime import datetime

app = Flask(__name__)

CITIES = [
    "New York City",
    "Los Angeles",
    "Chicago",
    "Houston",
    "Phoenix",
]

USCIS_EAD_URL = (
    "https://egov.uscis.gov/processing-times/api/"
    "formAccessTimes?formType=I-765"
)

# -----------------------
# Data sources
# -----------------------

def fetch_uscis_ead_days():
    try:
        r = requests.get(USCIS_EAD_URL, timeout=15)
        r.raise_for_status()
        data = r.json()
        days = []
        for item in data.get("processingTimes", []):
            md = item.get("medianDays")
            if isinstance(md, (int, float)):
                days.append(int(md))
        return max(days) if days else 180
    except Exception:
        return 180


# -----------------------
# Proxies
# -----------------------

def estimate_arrivals(location):
    return 220_000 if "new york" in location.lower() else 50_000

def estimate_shelter_capacity(location):
    return 80_000 if "new york" in location.lower() else 40_000

def estimate_housing_growth(location):
    return 22.5 if "new york" in location.lower() else 8.0

def estimate_fiscal_flows(location):
    if "new york" in location.lower():
        return 3_800_000_000, 1_600_000_000
    return 800_000_000, 500_000_000

def estimate_backlog_growth(location):
    return 35.0 if "new york" in location.lower() else 10.0


# -----------------------
# Scoring
# -----------------------

def compute_st_pii(data):
    ratio = data["arrivals"] / max(data["shelter_capacity"], 1)
    cap = 0 if ratio <= 0.9 else 10 if ratio <= 1.3 else 20 if ratio <= 2.0 else 25

    d = data["median_ead_days"]
    work = 0 if d < 30 else 8 if d < 90 else 15 if d < 180 else 20

    geo = 0 if data["arrivals"] < 20_000 else 7 if data["arrivals"] < 100_000 else 15

    h = data["housing_growth_pct"]
    housing = 0 if h < 5 else 8 if h < 15 else 15

    gap = data["local_spend"] - data["reimbursements"]
    fiscal = min(10.0, max(0.0, gap / 500_000_000 * 2))

    backlog = data["backlog_growth_pct"]
    inst = 0 if backlog < 5 else 5 if backlog < 20 else 10

    coord = 5

    return round(cap + work + geo + housing + fiscal + inst + coord, 1)


def safe_factor(score, cap=100.0):
    denom = 100.0 - score
    if denom <= 0:
        return cap
    return round(min(100.0 / denom, cap), 1)


def build_inputs(location):
    local_spend, reimbursements = estimate_fiscal_flows(location)
    return {
        "arrivals": estimate_arrivals(location),
        "shelter_capacity": estimate_shelter_capacity(location),
        "median_ead_days": fetch_uscis_ead_days(),
        "housing_growth_pct": estimate_housing_growth(location),
        "local_spend": local_spend,
        "reimbursements": reimbursements,
        "backlog_growth_pct": estimate_backlog_growth(location),
    }


# -----------------------
# Routes
# -----------------------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/score")
def score():
    location = request.args.get("location", "").strip()
    if not location:
        return jsonify({"error": "location parameter required"}), 400

    data = build_inputs(location)
    s = compute_st_pii(data)
    f = safe_factor(s)

    return jsonify({
        "location": location,
        "timestamp": datetime.utcnow().isoformat(),
        "score": s,
        "factor": f,
    })


@app.get("/")
@app.get("/dashboard")
def dashboard():
    city = request.args.get("location", CITIES[0]).strip() or CITIES[0]
    mode = request.args.get("mode", "B").strip().upper()
    if mode not in ("A", "B", "C"):
        mode = "B"

    data = build_inputs(city)
    score = compute_st_pii(data)
    factor = safe_factor(score)

    fixed_score = max(score - 18, 0)
    fixed_factor = safe_factor(fixed_score)

    return render_template(
        "dashboard.html",
        cities=CITIES,
        city=city,
        score=score,
        factor=factor,
        fixed_score=fixed_score,
        fixed_factor=fixed_factor,
        mode=mode,
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))