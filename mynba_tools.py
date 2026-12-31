"""MyNBA Tracker helper.

The app's Update Ratings button runs this on GitHub's computers (see pull.py).
You can also run it yourself from PowerShell or a Command Prompt:

    py mynba_tools.py ratings --out ratings.json            (all 30 teams)
    py mynba_tools.py ratings --out ratings.json --teams utah-jazz,boston-celtics
    py mynba_tools.py ratings --out ratings.json --players lauri-markkanen,jayson-tatum
    py mynba_tools.py stats --season 2027 --out stats.json  (2026-27 season)
    py mynba_tools.py shoes --out shoes.json --players "LaMelo Ball|Jayson Tatum"

Then use the app's import buttons to bring the .json file in.

ratings: 2kratings through Chrome (Selenium): overall, position, archetype,
         height, category ratings, classic attributes, intangibles,
         potential, badges and hot zones for every player on each team page.
stats:   the app gets these from ESPN by itself; this is a spare. Games,
         minutes, FGA and 3PA totals from Basketball Reference via
         basketball_reference_web_scraper, turned into FGA/36 and 3PA/36.
shoes:   the shoe model (brand and model, no colorway) each player wore in
         his last 10 games, from the game logs on colendri.com.
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone


def emit(kind, **kw):
    """One line per event, read by the app."""
    kw["t"] = kind
    print("@@" + json.dumps(kw), flush=True)


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


ALL_TEAMS = [
    "atlanta-hawks", "boston-celtics", "brooklyn-nets", "charlotte-hornets",
    "chicago-bulls", "cleveland-cavaliers", "dallas-mavericks", "denver-nuggets",
    "detroit-pistons", "golden-state-warriors", "houston-rockets", "indiana-pacers",
    "los-angeles-clippers", "los-angeles-lakers", "memphis-grizzlies", "miami-heat",
    "milwaukee-bucks", "minnesota-timberwolves", "new-orleans-pelicans",
    "new-york-knicks", "oklahoma-city-thunder", "orlando-magic",
    "philadelphia-76ers", "phoenix-suns", "portland-trail-blazers",
    "sacramento-kings", "san-antonio-spurs", "toronto-raptors",
    "utah-jazz", "washington-wizards",
]


# ---------------------------------------------------------------- ratings
HOT_ZONES = ("Under_the_Basket", "Close_Left", "Close_Middle", "Close_Right",
             "Mid_Left", "Mid_Elbow_Left", "Mid_Middle", "Mid_Elbow_Right", "Mid_Right",
             "Three_Left", "Three_Elbow_Left", "Three_Middle", "Three_Elbow_Right", "Three_Right")
REQUIRED = ("Close Shot", "Mid-Range Shot", "Three-Point Shot", "Layup")


def zone_heat(color):
    """#e53935 -> H (hot), #999999 -> N (neutral), a blue -> C (cold)."""
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    if r - max(g, b) > 60:
        return "H"
    if b - max(r, g) > 30:
        return "C"
    return "N"


# Chrome opens 2kratings once, then this reads each page's HTML from inside
# that window. Nothing else on the page (ads, pictures, scripts) is loaded, so
# a player takes well under a second and the site does far less work.
READ_JS = r"""
const urls = arguments[0], done = arguments[arguments.length - 1];
const sq = s => (s || '').replace(/\s+/g, ' ').trim();
const label = (el, drop) => { const c = el.cloneNode(true); c.querySelectorAll(drop).forEach(x => x.remove()); return sq(c.textContent); };
async function read(url) {
  try {
    const r = await fetch(url, {credentials: 'same-origin'});
    if (r.headers.get('cf-mitigated')) return {url, blocked: true};
    if (!r.ok) return {url, status: r.status, error: 'The page answered ' + r.status};
    const d = new DOMParser().parseFromString(await r.text(), 'text/html');
    const o = {url, attrs: {}, cats: {}, badges: {}, info: {}, zones: null};
    o.links = [...new Set([...d.querySelectorAll('a.player-name')].map(a => new URL(a.getAttribute('href') || '', location.origin).href))];
    o.name = sq((d.querySelector('h1') || {}).textContent);
    const op = [...d.querySelectorAll('p')].find(p => sq(p.textContent) === 'OVERALL');
    if (op) { const sp = [...d.querySelectorAll('span')].filter(x => x.compareDocumentPosition(op) & Node.DOCUMENT_POSITION_FOLLOWING); o.ovr = sq((sp[sp.length - 1] || {}).textContent); }
    for (const p of d.querySelectorAll('p')) for (const k of ['Position', 'Archetype', 'Height']) {
      const t = sq(p.textContent); if (!(k in o.info) && t.startsWith(k + ':')) o.info[k] = sq(t.slice(k.length + 1)); }
    d.querySelectorAll('#nav-attributes-classic li.mb-1').forEach(li => { const b = li.querySelector('span.attribute-box'); if (!b) return;
      const v = sq(b.textContent), n = label(li, 'span.attribute-box, .exponent').replace(/^[+-]\d+\s*/, ''); if (n && v) o.attrs[/^intangibles$/i.test(n) ? 'Intangibles' : n] = v; });
    d.querySelectorAll('h4.card-title').forEach(h => { const b = h.querySelector('span.attribute-box'); if (!b) return;
      const v = sq(b.textContent), n = label(h, 'span.attribute-box, .exponent').replace(/^[+-]\d+\s*/, '');
      if (n.includes('Intangibles')) o.attrs.Intangibles = v; else if (n.includes('Potential')) o.pot = v;
      else if (['Outside Scoring', 'Inside Scoring', 'Playmaking', 'Athleticism', 'Defense', 'Rebounding'].includes(n) && /^\d+$/.test(v)) o.cats[n] = +v; });
    // one card per badge: the picture's alt text names it, its file is NN-badge-name-tier.png
    d.querySelectorAll('#pills-all img[data-src]').forEach(i => { const n = sq(i.alt || i.title), t = (i.getAttribute('data-src') || '').split('/').pop().replace(/\.[^.]*$/, '').split('-').pop().toUpperCase(); if (n && t) o.badges[n] = t; });
    // the court drawing's style names each zone in a comment above its fill: /* Close_Left */ .cls-2 { fill: #999999; }
    const st = d.querySelector('#nav-hotzones svg style');
    if (st) { o.zones = {}; const re = /\/\*\s*([A-Za-z_]+)\s*\*\/\s*\.cls-\d+\s*\{\s*fill:\s*(#[0-9a-fA-F]{3,6})/g; let m; while ((m = re.exec(st.textContent))) o.zones[m[1]] = m[2]; }
    return o;
  } catch (e) { return {url, error: String(e && e.message || e)}; }
}
Promise.all(urls.map(read)).then(done);
"""


class Blocked(Exception):
    """2kratings turned the scraper away; stop rather than push."""


def player_row(o):
    """One page's answer -> the row the app reads."""
    if o.get("error"):
        raise Exception(o["error"])
    if not o.get("name") or not o.get("ovr"):
        raise Exception("Could not read the player's name or overall")
    missing = [a for a in REQUIRED if a not in o["attrs"]]
    if missing:
        raise Exception("Missing required attributes: %s" % missing)
    z = o.get("zones") or {}
    return {
        "name": o["name"],
        "hz": "".join(zone_heat(z[k]) for k in HOT_ZONES) if all(k in z for k in HOT_ZONES) else "",
        "pos": o["info"].get("Position", ""),
        "ovr": o["ovr"],
        "pot": o.get("pot", ""),
        "arch": o["info"].get("Archetype", ""),
        # Height reads like 7'1" (216cm); keep the feet and inches
        "ht": re.sub(r"\s*\(.*\)\s*$", "", o["info"].get("Height", "")),
        "cats": o["cats"],
        "attrs": o["attrs"],
        "badges": o["badges"],
        "url": o["url"],
    }


# Ad networks on 2kratings player pages (December 2026). Their nested ad
# frames crash chromedriver 158 (a stack overflow) every few players and use
# gigabytes of memory, so the scraper's own Chrome window doesn't load them.
AD_HOSTS = [
    "pub.network", "gumgum.com", "smartadserver.com", "ad-delivery.net",
    "criteo.com", "criteo.net", "doubleclick.net", "pubmatic.com",
    "amazon-adsystem.com", "rubiconproject.com", "primis.tech", "adnxs.com",
    "yieldmo.com", "adsrvr.org", "lijit.com", "3lift.com", "indexww.com",
    "googlesyndication.com", "googletagservices.com", "adtrafficquality.google",
    "durationmedia.net", "id5-sync.com", "liadm.com", "onetag-sys.com",
    "undertone.com", "seedtag.com", "media.net", "a-mo.net",
    "adsafeprotected.com", "4dvertible.com", "rlcdn.com", "fsrv.io",
    "ingage.tech", "t13.io", "ccgateway.net",
]


def start_chrome(webdriver):
    """Chrome for the scraper: no ad networks, and give up on a page after 40
    seconds."""
    driver = webdriver.Chrome()
    try:
        driver.execute_cdp_cmd("Network.enable", {})
        driver.execute_cdp_cmd("Network.setBlockedURLs", {"urls": ["*%s*" % h for h in AD_HOSTS]})
    except Exception as e:
        emit("log", msg="Could not switch off ads in Chrome (%s); carrying on" % (str(e)[:80] or type(e).__name__))
    driver.set_page_load_timeout(40)
    driver.set_script_timeout(90)
    driver.set_window_size(1600, 1000)
    return driver


def chrome_alive(driver):
    try:
        driver.current_url
        return True
    except Exception:
        return False


def close_chrome(driver):
    """Quit Chrome. If chromedriver already crashed, quit() can't reach the
    window, so close its tabs through Chrome's own debugging port instead;
    Chrome exits when its last tab closes."""
    addr = ""
    try:
        addr = (driver.capabilities.get("goog:chromeOptions") or {}).get("debuggerAddress") or ""
    except Exception:
        pass
    try:
        driver.quit()
    except Exception:
        pass
    if not addr:
        return
    import urllib.request
    try:
        tabs = json.load(urllib.request.urlopen("http://%s/json/list" % addr, timeout=5))
        for t in tabs:
            if t.get("type") == "page":
                urllib.request.urlopen(urllib.request.Request(
                    "http://%s/json/close/%s" % (addr, t["id"]), method="PUT"), timeout=5).read()
    except Exception:
        pass  # already gone


def ratings(args):
    try:
        from selenium import webdriver
    except ImportError:
        emit("error", msg="Selenium is not installed. Run: py -m pip install selenium")
        return 2

    picked = [x.strip() for x in (getattr(args, "players", "") or "").split(",") if x.strip()]
    teams = [] if picked else ([t.strip() for t in (args.teams or "").split(",") if t.strip()] or ALL_TEAMS)
    base_url = "https://www.2kratings.com"
    out = {"source": "2kratings", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "teams": teams, "players": [], "failed": []}
    driver = None

    def open_site():
        nonlocal driver
        if driver is not None:
            close_chrome(driver)
        driver = start_chrome(webdriver)
        driver.get("%s/teams/%s" % (base_url, teams[0] if teams else "utah-jazz"))
        if "just a moment" in (driver.title or "").lower():
            raise Blocked()

    def read(urls):
        """Two pages at a time with a short rest between; one more try for a page that failed."""
        got = {}
        for attempt in (1, 2):
            todo = [u for u in urls if u not in got or (got[u].get("error") and got[u].get("status") != 404)]
            for i in range(0, len(todo), 2):
                pair = todo[i:i + 2]
                try:
                    ans = driver.execute_async_script(READ_JS, pair) or []
                except Exception as e:
                    if not chrome_alive(driver):
                        emit("log", msg="Chrome stopped responding; restarting it")
                        open_site()
                    ans = [{"url": u, "error": (str(e).splitlines() or [type(e).__name__])[0][:200]} for u in pair]
                for o in ans:
                    if o.get("blocked"):
                        raise Blocked()
                    got[o["url"]] = o
                    if attempt == 2 or not o.get("error"):
                        yield o
                    elif o.get("status") == 404:
                        yield o
                if any(o.get("status") == 429 for o in ans):
                    emit("log", msg="2kratings asked for a slower pace; waiting 30 seconds")
                    time.sleep(30)
                time.sleep(0.3)

    def players(urls, extra):
        """Read these player pages into the results."""
        for k, o in enumerate(read(urls)):
            tag = extra(o["url"])
            try:
                row = player_row(o)
            except Exception as e:
                err = str(e)[:200]
                out["failed"].append(dict({"url": o["url"], "error": err}, **tag))
                emit("fail", url=o["url"], msg=err)
                continue
            row.update(tag)
            out["players"].append(row)
            emit("player", name=row["name"], ovr=row["ovr"], j=k + 1, m=len(urls))

    try:
        emit("log", msg="Starting Chrome")
        open_site()
        for ti, team in enumerate(teams):
            emit("team", i=ti + 1, n=len(teams), team=team)
            url = "%s/teams/%s" % (base_url, team)
            page = list(read([url]))[-1]
            links = page.get("links") or []
            if not links:
                err = page.get("error") or "No players on the team page"
                out["failed"].append({"url": url, "team": team, "error": err})
                emit("fail", url=url, msg=err)
            emit("log", msg="%s: %d players" % (team, len(links)))
            players(links, lambda u: {"team": team})
            save(args.out, out)
        # just the player pages asked for (the Ratings Update Helper: tonight's two rosters)
        if picked:
            players(["%s/%s" % (base_url, x) for x in picked], lambda u: {"slug": u.rsplit("/", 1)[-1]})
    except Blocked:
        save(args.out, out)
        emit("error", msg="2kratings asked for a bot check, so the pull stopped. Try again later, or paste a team page instead.")
        return 3
    finally:
        if driver is not None:
            close_chrome(driver)
    save(args.out, out)
    emit("done", count=len(out["players"]), failed=len(out["failed"]), out=args.out)
    return 0


# ---------------------------------------------------------------- shoes
# Colendri (colendri.com) logs the shoes NBA players wear in each game. A
# player's page has a game log whose shoe column names a colorway
# ("Jordan Tatum 5 Snowfight"); that colorway's own page names its "Main
# model" ("Jordan Tatum 5"), which is all the app keeps. Colorway -> model
# answers are cached in colendri-models.json beside this script.
COLENDRI = "https://www.colendri.com"
UA = "shoe-log-helper/1.0"  # Colendri refuses Python's default name but accepts a plain one


def web_get(path, tries=2):
    import urllib.request
    url = path if path.startswith("http") else COLENDRI + path
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception:
            if k + 1 == tries:
                raise
            time.sleep(2)
    return ""


def plain(s):
    """Tags out, entities decoded, runs of space squeezed."""
    import html as _h
    return " ".join(_h.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def name_key(n):
    import unicodedata
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    n = re.sub(r"[^a-z ]", "", n.replace("-", " "))
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def colendri_find(name):
    """The player's Colendri page path, from the site's own search."""
    import urllib.parse
    txt = web_get("/search/?mode=suggestions&q=" + urllib.parse.quote(name))
    hits = [r for r in json.loads(txt).get("results", []) if r.get("type_key") == "players" and r.get("url")]
    want = name_key(name)
    for r in hits:
        if name_key(r.get("title", "")) == want:
            return r["url"]
    # one player hit with the same last name (e.g. a nickname on one side)
    if len(hits) == 1 and name_key(hits[0].get("title", "")).split()[-1:] == want.split()[-1:]:
        return hits[0]["url"]
    return None


def colendri_games(page):
    """[(date, colorway, colorway path)] newest first, from the game log table."""
    i = page.lower().find("game-by-game")
    if i < 0:
        return []
    j = page.find("</table>", i)
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page[i:j], re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(tds) < 4:
            continue
        d = plain(tds[0])
        href = re.findall(r'href="(/shoes/[^"]+)"', tds[3]) or re.findall(r'href="(/shoes/[^"]+)"', tds[2])
        cw = plain(tds[3])
        if re.match(r"\d{4}-\d\d-\d\d$", d) and href and cw and cw != "—":
            out.append((d, cw, href[0]))
    return out


def colendri_rotation(page):
    """Model names in the page's "Shoe rotation" list (they include the brand)."""
    i = page.lower().find("shoe rotation")
    k = page.lower().find("winning rotation", i)
    if i < 0:
        return []
    t = "|".join(x.strip() for x in plain(re.sub(r"<", "|<", page[i:k if k > 0 else i + 20000])).split("|") if x.strip())
    return re.findall(r"\|([^|]+?)\|\d+ games?\|[\d.]+%", t)


def colendri_model(href, cache, rotation, cw):
    if href in cache:
        return cache[href]
    model = ""
    try:
        page = web_get(href)
        # <small>Main model</small> <strong>Puma MB.05</strong>; a page that
        # is itself a model (not a colorway) has no such card
        m = re.search(r"<small>\s*Main model\s*</small>\s*<strong>([^<]+)</strong>", page)
        model = plain(m.group(1)) if m else ""
        time.sleep(0.4)
    except Exception:
        pass
    if not model:  # fall back to the longest rotation model the colorway starts with
        fits = [r for r in rotation if cw == r or cw.startswith(r + " ")]
        model = max(fits, key=len) if fits else cw
    cache[href] = model
    return model


def shoes(args):
    import os
    cache_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "colendri-models.json")
    try:
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    want = [x for x in args.players.split("|") if x.strip()]
    out = {"source": "colendri", "at": datetime.now().isoformat(timespec="seconds"), "players": [], "failed": []}
    emit("log", msg="Reading shoes for %d players from Colendri" % len(want))
    for pi, item in enumerate(want):
        name, _, url = item.partition("=")
        name = name.strip()
        emit("team", team="Colendri", i=pi + 1, n=len(want))
        try:
            if not url:
                url = colendri_find(name)
                time.sleep(0.4)
            if not url:
                raise Exception("no Colendri page found")
            try:
                page = web_get(url)
            except Exception:
                if not item.partition("=")[2]:
                    raise
                url = colendri_find(name)  # the saved page moved; look him up again
                if not url:
                    raise Exception("no Colendri page found")
                page = web_get(url)
            games = colendri_games(page)[: args.games]
            if not games:
                raise Exception("no games with shoes logged")
            rot = colendri_rotation(page)
            log = [{"d": d, "m": colendri_model(h, cache, rot, cw)} for d, cw, h in games]
            out["players"].append({"name": name, "url": url, "games": log})
            emit("player", name=name, ovr=log[0]["m"], j=1, m=1)
        except Exception as e:
            out["failed"].append({"name": name, "msg": str(e)[:160]})
            emit("fail", url=name, msg=str(e)[:160])
        if (pi + 1) % 5 == 0:
            save(args.out, out)
        time.sleep(0.4)
    try:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass
    save(args.out, out)
    emit("done", count=len(out["players"]), failed=len(out["failed"]), out=args.out)
    return 0


# ---------------------------------------------------------------- stats
def stats_from_library(season):
    from basketball_reference_web_scraper import client
    rows = client.players_season_totals(season_end_year=season)
    agg = {}
    for r in rows:
        key = r.get("slug") or r.get("name")
        a = agg.setdefault(key, {"name": r.get("name", ""), "teams": [], "gp": 0, "mp": 0, "fga": 0, "tpa": 0})
        a["gp"] += r.get("games_played") or 0
        a["mp"] += r.get("minutes_played") or 0
        a["fga"] += r.get("attempted_field_goals") or 0
        a["tpa"] += r.get("attempted_three_point_field_goals") or 0
        team = r.get("team")
        a["teams"].append(getattr(team, "value", str(team or "")))
    return list(agg.values())


def stats_from_page(season):
    """Fallback: read the Basketball Reference totals table directly."""
    import io
    import pandas as pd
    import requests
    url = "https://www.basketball-reference.com/leagues/NBA_%d_totals.html" % season
    # Send requests' own default header, like the library does: Basketball
    # Reference answers a bare "Mozilla/5.0" with a 403 bot-check page.
    resp = requests.get(url, timeout=30)
    if resp.status_code != 200:
        raise Exception("Basketball Reference answered %d; try again later or import a stats file" % resp.status_code)
    df = pd.read_html(io.StringIO(resp.text), attrs={"id": "totals_stats"})[0]
    df = df[df["Player"].astype(str) != "Player"]
    team_col = "Team" if "Team" in df.columns else "Tm"
    out = {}
    for _, r in df.iterrows():
        name = str(r["Player"]).rstrip("*")
        if name.startswith("League Average"):
            continue
        tm = str(r.get(team_col, ""))
        combined = tm.endswith("TM") or tm == "TOT"
        num = lambda c: float(r[c]) if str(r.get(c, "")) not in ("", "nan") else 0.0
        row = {"name": name, "teams": [tm], "gp": num("G"), "mp": num("MP"), "fga": num("FGA"), "tpa": num("3PA")}
        if name not in out or combined:
            out[name] = row
    return list(out.values())


def stats(args):
    season = int(args.season)
    emit("log", msg="Reading the %d-%02d season from Basketball Reference" % (season - 1, season % 100))
    try:
        rows = stats_from_library(season)
        src = "basketball_reference_web_scraper"
    except Exception as e:
        emit("log", msg="The scraper library failed (%s); reading the page directly" % (str(e)[:120] or type(e).__name__))
        rows = stats_from_page(season)
        src = "basketball-reference.com"
    players = []
    for a in rows:
        if not a["mp"]:
            continue
        players.append({
            "name": a["name"],
            "team": a["teams"][-1] if len(a["teams"]) == 1 else "%dTM" % len(a["teams"]),
            "gp": int(a["gp"]),
            "fga36": round(a["fga"] * 36.0 / a["mp"], 1),
            "tpa36": round(a["tpa"] * 36.0 / a["mp"], 1),
        })
    save(args.out, {"source": src, "season": season, "at": datetime.now().isoformat(timespec="seconds"), "players": players})
    emit("done", count=len(players), out=args.out)
    return 0


def main():
    ap = argparse.ArgumentParser(description="MyNBA Tracker helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("ratings")
    r.add_argument("--out", required=True)
    r.add_argument("--teams", default="")
    r.add_argument("--players", default="")
    s = sub.add_parser("stats")
    s.add_argument("--season", required=True)
    s.add_argument("--out", required=True)
    h = sub.add_parser("shoes")
    h.add_argument("--out", required=True)
    h.add_argument("--players", required=True, help='"Name|Name=/players/page/|..."')
    h.add_argument("--games", type=int, default=10)
    sub.add_parser("check")
    args = ap.parse_args()
    if args.cmd == "check":
        missing = []
        for mod in ("selenium", "pandas", "requests", "basketball_reference_web_scraper"):
            try:
                __import__(mod)
            except Exception:
                missing.append(mod)
        emit("check", missing=missing, python=sys.version.split()[0])
        return 0
    try:
        return ratings(args) if args.cmd == "ratings" else shoes(args) if args.cmd == "shoes" else stats(args)
    except Exception as e:
        emit("error", msg=(str(e).splitlines() or [type(e).__name__])[0][:300])
        return 1


if __name__ == "__main__":
    sys.exit(main())
