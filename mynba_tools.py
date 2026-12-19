"""MyNBA Tracker helper.

The MyNBA Tracker desktop app writes this file and runs it for you. You can
also run it yourself from a Command Prompt:

    py mynba_tools.py ratings --out ratings.json            (all 30 teams)
    py mynba_tools.py ratings --out ratings.json --teams utah-jazz,boston-celtics
    py mynba_tools.py ratings --out ratings.json --players lauri-markkanen,jayson-tatum
    py mynba_tools.py stats --season 2027 --out stats.json  (2026-27 season)
    py mynba_tools.py shoes --out shoes.json --players "LaMelo Ball|Jayson Tatum"

Then use "Import A File" in the app to bring the .json file in.

ratings: your 2kratings scraper (Selenium + Chrome), unchanged in what it
         reads: overall, position, classic attributes, intangibles,
         potential and badges for every player on each team page.
stats:   games, minutes, FGA and 3PA totals from Basketball Reference via
         basketball_reference_web_scraper, turned into FGA/36 and 3PA/36.
shoes:   the shoe model (brand and model, no colorway) each player wore in
         his last 10 games, from the game logs on colendri.com.
"""
import argparse
import json
import re
import sys
import time
from datetime import datetime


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
NOTICE = {"closed": 0}


def close_adblock_notice(driver, By):
    """2kratings shows "Looks like your ad blocker is on" because the scraper's
    Chrome skips ads; take the notice's own "Continue without supporting us"."""
    for el in driver.find_elements(By.XPATH, "//*[normalize-space(text())='Continue without supporting us']"):
        try:
            try:
                el.click()
            except Exception:
                driver.execute_script("arguments[0].click();", el)
            NOTICE["closed"] += 1
            if NOTICE["closed"] == 1:
                emit("log", msg="Closed 2kratings' ad-blocker notice (Continue without supporting us)")
            return True
        except Exception:
            continue
    return False


CATEGORIES = ("Outside Scoring", "Inside Scoring", "Playmaking", "Athleticism", "Defense", "Rebounding")
HOT_ZONES = ("Under_the_Basket", "Close_Left", "Close_Middle", "Close_Right",
             "Mid_Left", "Mid_Elbow_Left", "Mid_Middle", "Mid_Elbow_Right", "Mid_Right",
             "Three_Left", "Three_Elbow_Left", "Three_Middle", "Three_Elbow_Right", "Three_Right")


def zone_heat(color):
    """#e53935 → H (hot), #999999 → N (neutral), a blue → C (cold)."""
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    if r - max(g, b) > 60:
        return "H"
    if b - max(r, g) > 30:
        return "C"
    return "N"


def scrape_player(driver, By, EC, WebDriverWait, player_url):
    driver.get(player_url)
    wait = WebDriverWait(driver, 10)
    wait.until(EC.presence_of_element_located((By.TAG_NAME, "h1")))
    close_adblock_notice(driver, By)

    # --- force the classic attribute view ---
    classic_button = wait.until(
        EC.presence_of_element_located((By.ID, "nav-attributes-classic-tab"))
    )
    driver.execute_script("""
    let ads = document.querySelectorAll("iframe[id*='google_ads']");
    ads.forEach(ad => ad.remove());
    """)
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", classic_button)
    time.sleep(0.5)
    try:
        classic_button.click()
    except Exception:
        driver.execute_script("arguments[0].click();", classic_button)
    time.sleep(1)
    wait.until(EC.presence_of_element_located(
        (By.CSS_SELECTOR, "#nav-attributes-classic li.mb-1 span.attribute-box")))
    close_adblock_notice(driver, By)  # it can appear a moment after the page loads

    # Selenium's .text is "" for anything it doesn't count as visible at that
    # moment, which on these pages happens now and then to whole sections, so
    # fall back to the element's raw text (the same words when it is visible).
    def txt(el):
        return " ".join((el.text or el.get_attribute("textContent") or "").split())

    stats = {"Player": txt(driver.find_element(By.TAG_NAME, "h1"))}

    # --- overall ---
    try:
        stats["Overall"] = txt(driver.find_element(
            By.XPATH, "//p[contains(text(),'OVERALL')]/preceding::span[1]"))
    except Exception:
        stats["Overall"] = ""
    if not stats["Player"] or not stats["Overall"]:
        raise Exception("Could not read the player's name or overall")

    # --- position, archetype, height (the "2K Info" lines) ---
    info = {}
    for block in driver.find_elements(By.CSS_SELECTOR, "p"):
        text = txt(block)
        for key in ("Position", "Archetype", "Height"):
            if key not in info and text.startswith(key + ":"):
                info[key] = text.split(":", 1)[1].strip()
        if len(info) == 3:
            break
    stats["Position"] = info.get("Position", "")
    # Height reads like 7'1" (216cm); keep the feet and inches
    stats["Height"] = re.sub(r"\s*\(.*\)\s*$", "", info.get("Height", ""))
    stats["Archetype"] = info.get("Archetype", "")

    # --- attributes ---
    attrs = {}
    for row in driver.find_elements(By.CSS_SELECTOR, "#nav-attributes-classic li.mb-1"):
        try:
            value = txt(row.find_element(By.CSS_SELECTOR, "span.attribute-box"))
            name_part = txt(row).replace(value, "", 1).strip()
            name_part = re.sub(r"^[\+\-]\d+\s*", "", name_part).strip()
            if name_part.lower() == "intangibles":
                name_part = "Intangibles"
            if name_part and value:
                attrs[name_part] = value
        except Exception:
            continue

    required = ["Close Shot", "Mid-Range Shot", "Three-Point Shot", "Layup"]
    missing = [a for a in required if a not in attrs]
    if missing:
        raise Exception("Missing required attributes: %s" % missing)

    # --- category ratings (Outside Scoring, Defense...), intangibles, potential ---
    cats = {}
    for card in driver.find_elements(By.CSS_SELECTOR, "h4.card-title"):
        try:
            value = txt(card.find_element(By.CSS_SELECTOR, "span.attribute-box"))
            name = txt(card).replace(value, "", 1).strip()
            if "Intangibles" in name:
                attrs["Intangibles"] = value
            elif "Potential" in name:
                stats["Potential"] = value
            elif name in CATEGORIES and value.isdigit():
                cats[name] = int(value)
        except Exception:
            continue

    # --- badges ---
    # One card per badge in the "All Badges" pane: the image's alt text is the
    # badge name and its file is NN-badge-name-tier.png, where tier is
    # hof, gold, silver or bronze (2K27 layout, December 2026).
    badges = {}
    cards = driver.execute_script(
        "return [...document.querySelectorAll('#pills-all img[data-src]')]"
        ".map(i => [i.alt || i.title || '', i.getAttribute('data-src') || ''])") or []
    for name, src in cards:
        name = (name or "").strip()
        tier = src.split("/")[-1].rsplit(".", 1)[0].split("-")[-1].upper()
        if name and tier:
            badges[name] = tier

    # --- hot zones ---
    # The court drawing's <style> names each zone in a comment above its fill,
    # e.g. /* Close_Left */ .cls-2 { fill: #999999; }: red is hot, grey
    # neutral, blue cold. Saved as one letter per zone (H, N or C) in HOT_ZONES order.
    hz = ""
    try:
        fills = driver.execute_script(r"""
            const s = document.querySelector('#nav-hotzones svg style');
            if (!s) return null;
            const out = {}, re = /\/\*\s*([A-Za-z_]+)\s*\*\/\s*\.cls-\d+\s*\{\s*fill:\s*(#[0-9a-fA-F]{3,6})/g;
            let m; while ((m = re.exec(s.textContent))) out[m[1]] = m[2];
            return out""") or {}
        if all(z in fills for z in HOT_ZONES):
            hz = "".join(zone_heat(fills[z]) for z in HOT_ZONES)
    except Exception:
        pass

    return {
        "name": stats["Player"],
        "hz": hz,
        "pos": stats["Position"],
        "ovr": stats["Overall"],
        "pot": stats.get("Potential", ""),
        "arch": stats["Archetype"],
        "ht": stats["Height"],
        "cats": cats,
        "attrs": attrs,
        "badges": badges,
        "url": player_url,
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
    """Chrome for the scraper: no ad networks, and give up on a page after 30
    seconds. (Pages must still load fully: parts of a player page stay hidden
    until then, and Selenium reads hidden text as blank.)"""
    driver = webdriver.Chrome()
    try:
        driver.execute_cdp_cmd("Network.enable", {})
        driver.execute_cdp_cmd("Network.setBlockedURLs", {"urls": ["*%s*" % h for h in AD_HOSTS]})
    except Exception as e:
        emit("log", msg="Could not switch off ads in Chrome (%s); carrying on" % (str(e)[:80] or type(e).__name__))
    driver.set_page_load_timeout(30)
    driver.maximize_window()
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
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
    except ImportError:
        emit("error", msg="Selenium is not installed. Run: py -m pip install selenium")
        return 2

    picked = [x.strip() for x in (getattr(args, "players", "") or "").split(",") if x.strip()]
    teams = [] if picked else ([t.strip() for t in (args.teams or "").split(",") if t.strip()] or ALL_TEAMS)
    base_url = "https://www.2kratings.com"
    out = {"source": "2kratings", "at": datetime.now().isoformat(timespec="seconds"),
           "teams": teams, "players": [], "failed": []}

    emit("log", msg="Starting Chrome")
    driver = start_chrome(webdriver)

    def recover():
        """If Chrome died (closed, crashed or stuck on an ad), start a new one."""
        nonlocal driver
        if chrome_alive(driver):
            return
        emit("log", msg="Chrome stopped responding; restarting it")
        close_chrome(driver)
        driver = start_chrome(webdriver)

    try:
        for ti, team in enumerate(teams):
            emit("team", i=ti + 1, n=len(teams), team=team)
            urls = []
            for attempt in (1, 2):
                try:
                    driver.get("%s/teams/%s" % (base_url, team))
                    WebDriverWait(driver, 10).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, "a.player-name")))
                    for p in driver.find_elements(By.CSS_SELECTOR, "a.player-name"):
                        u = p.get_attribute("href")
                        if u and u not in urls:
                            urls.append(u)
                    break
                except Exception as e:
                    recover()
                    if attempt == 2:
                        err = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
                        out["failed"].append({"url": "%s/teams/%s" % (base_url, team), "team": team, "error": err})
                        emit("fail", url="%s/teams/%s" % (base_url, team), msg=err)
            emit("log", msg="%s: %d players" % (team, len(urls)))
            for pi, url in enumerate(urls):
                row = None
                for attempt in (1, 2):
                    try:
                        row = scrape_player(driver, By, EC, WebDriverWait, url)
                        break
                    except Exception as e:
                        err = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
                        recover()
                        if attempt == 2:
                            out["failed"].append({"url": url, "team": team, "error": err})
                            emit("fail", url=url, msg=err)
                if row:
                    row["team"] = team
                    out["players"].append(row)
                    emit("player", name=row["name"], ovr=row["ovr"], j=pi + 1, m=len(urls))
            save(args.out, out)  # save after each team, like the original script
        # just the player pages asked for (the Ratings Update Helper: tonight's two rosters)
        for pi, slug in enumerate(picked):
            url = "%s/%s" % (base_url, slug)
            row = None
            for attempt in (1, 2):
                try:
                    row = scrape_player(driver, By, EC, WebDriverWait, url)
                    break
                except Exception as e:
                    err = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
                    recover()
                    if attempt == 2:
                        out["failed"].append({"url": url, "slug": slug, "error": err})
                        emit("fail", url=url, msg=err)
            if row:
                row["slug"] = slug
                out["players"].append(row)
                emit("player", name=row["name"], ovr=row["ovr"], j=pi + 1, m=len(picked))
            if pi % 5 == 4:
                save(args.out, out)
    finally:
        close_chrome(driver)
    save(args.out, out)
    emit("done", count=len(out["players"]), failed=len(out["failed"]), out=args.out, notices=NOTICE["closed"])
    return 0


# ---------------------------------------------------------------- shoes
# Colendri (colendri.com) logs the shoes NBA players wear in each game. A
# player's page has a game log whose shoe column names a colorway
# ("Jordan Tatum 5 Snowfight"); that colorway's own page names its "Main
# model" ("Jordan Tatum 5"), which is all the app keeps. Colorway -> model
# answers are cached in colendri-models.json beside this script.
COLENDRI = "https://www.colendri.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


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
