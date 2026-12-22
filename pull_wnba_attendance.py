"""
Pull every 2026 WNBA game with its attendance from ESPN (free, no API key).
Makes 2 CSVs for the Power BI dashboard:
  wnba_games_2026.csv  -> one row per game (date, teams, score, attendance, venue)
  wnba_teams.csv       -> one row per team (code, name, conference)
Run (from the repo root in a Codespace):
  pip install requests pandas
  python dashboard/pull_wnba_attendance.py
"""
import os
import time
from datetime import date, timedelta
import requests
import pandas as pd

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba"
SEASON_START = date(2026, 5, 1)
SEASON_END = date(2026, 10, 31)
SLEEP = 0.3
OUT_DIR = os.path.dirname(os.path.abspath(__file__))

CONFERENCE = {
    "ATL": "Eastern", "CHI": "Eastern", "CON": "Eastern", "IND": "Eastern",
    "NY": "Eastern", "TOR": "Eastern", "WSH": "Eastern",
    "DAL": "Western", "GS": "Western", "LV": "Western", "LA": "Western",
    "MIN": "Western", "PHX": "Western", "POR": "Western", "SEA": "Western",
}
SEASON_TYPE = {2: "Regular Season", 3: "Playoffs"}   # 1 = preseason, 4 = All-Star (skipped)


def get_json(url, tries=3):
    for attempt in range(1, tries + 1):
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            if attempt == tries:
                print(f"  ❌ {url} ({e})")
                return None
            time.sleep(2 * attempt)


def to_int(v):
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


games, teams = [], {}
day = SEASON_START
print(f"📡 Scanning {SEASON_START} → {SEASON_END} ...")
while day <= SEASON_END:
    data = get_json(f"{BASE}/scoreboard?dates={day.strftime('%Y%m%d')}")
    for ev in (data or {}).get("events", []):
        stype = (ev.get("season") or {}).get("type")
        comp = (ev.get("competitions") or [{}])[0]
        if stype not in SEASON_TYPE or not comp.get("status", {}).get("type", {}).get("completed"):
            continue
        sides = {c.get("homeAway"): c for c in comp.get("competitors", [])}
        home, away = sides.get("home"), sides.get("away")
        if not home or not away:
            continue
        h, a = home["team"], away["team"]
        for t in (h, a):
            code = t.get("abbreviation")
            teams[code] = {"team_code": code,
                           "team_name": t.get("displayName"),
                           "conference": CONFERENCE.get(code, "Unknown")}
        if h.get("abbreviation") not in CONFERENCE or a.get("abbreviation") not in CONFERENCE:
            continue  # skip exhibition / non-WNBA teams

        # Attendance + venue: scoreboard usually has it; fall back to the game summary
        attendance = to_int(comp.get("attendance"))
        venue = (comp.get("venue") or {}).get("fullName")
        if not attendance or not venue:
            summ = get_json(f"{BASE}/summary?event={ev['id']}") or {}
            info = summ.get("gameInfo") or {}
            attendance = attendance or to_int(info.get("attendance"))
            venue = venue or (info.get("venue") or {}).get("fullName")
            time.sleep(SLEEP)

        hs, as_ = to_int(home.get("score")), to_int(away.get("score"))
        games.append({
            "game_id": ev["id"],
            "game_date": day.isoformat(),
            "day_of_week": day.strftime("%A"),
            "is_weekend": day.weekday() >= 4,          # Fri, Sat, Sun
            "month": day.strftime("%B"),
            "season_type": SEASON_TYPE[stype],
            "home_team": h.get("abbreviation"),
            "away_team": a.get("abbreviation"),
            "home_score": hs,
            "away_score": as_,
            "home_win": (hs or 0) > (as_ or 0),
            "point_margin": abs((hs or 0) - (as_ or 0)),
            "attendance": attendance,
            "venue": venue,
        })
    if data and data.get("events"):
        print(f"   {day}: {len(games)} games so far")
    day += timedelta(days=1)
    time.sleep(SLEEP)

df = pd.DataFrame(games).drop_duplicates("game_id").sort_values("game_date")
teams_df = pd.DataFrame([t for t in teams.values() if t["team_code"] in CONFERENCE]).sort_values("team_code")

df.to_csv(os.path.join(OUT_DIR, "wnba_games_2026.csv"), index=False)
teams_df.to_csv(os.path.join(OUT_DIR, "wnba_teams.csv"), index=False)

print(f"\n✅ {len(df)} games saved to dashboard/wnba_games_2026.csv")
print(f"✅ {len(teams_df)} teams saved to dashboard/wnba_teams.csv")
missing = df["attendance"].isna().sum()
print(f"🔎 Games missing attendance: {missing}")
if len(df):
    print(f"📊 Average attendance: {df['attendance'].mean():,.0f}")
    