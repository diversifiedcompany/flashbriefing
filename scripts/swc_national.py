"""Build the SWC national Alexa briefing from the latest WPC short-range headlines."""
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

SOURCE = "https://forecast.weather.gov/product.php?site=NWS&issuedby=SPD&product=PMD&format=txt&version=1"
if len(sys.argv) > 1:
    page = Path(sys.argv[1]).read_text()
else:
    with urlopen(Request(SOURCE, headers={"User-Agent": "StevensWeatherCenter/1.0 (stevensweathercenter.com/contact)"}), timeout=45) as response:
        page = response.read().decode("utf-8")
blocks = re.findall(r"<pre\b[^>]*>(.*?)</pre>", page, re.I | re.S)
product = next(html.unescape(block) for block in blocks if "PMDSPD" in block and "Short Range Forecast Discussion" in block)
stamp = re.search(r"^(\d{1,4}) (AM|PM) (EST|EDT) (\w{3} \w{3} \d{1,2} \d{4})\s*$", product, re.M)
if not stamp:
    raise ValueError("Missing WPC issuance time")
issued = datetime.strptime(stamp[1].zfill(4) + " " + stamp[2] + " " + stamp[4], "%I%M %p %a %b %d %Y").replace(tzinfo=ZoneInfo("America/New_York"))
if not timedelta(0) <= datetime.now(timezone.utc) - issued <= timedelta(hours=30):
    raise ValueError("Source is stale or future-dated")
headlines = []
for block in re.split(r"\n\s*\n", product):
    if block.strip().startswith("..."):
        sentence = " ".join(block.strip().strip(".").split()).replace("the the ", "the ")
        if sentence:
            headlines.append(sentence.rstrip(".") + ".")
if not headlines:
    raise ValueError("No national forecast headlines found")
text = "Here is the national outlook from Stevens Weather Center for " + issued.strftime("%A, %B %d").replace(" 0", " ") + ". " + " ".join(headlines) + " Forecast from the National Weather Service Weather Prediction Center."
if len(text) > 4500:
    raise ValueError("Briefing exceeds the speech budget")
item = {"uid": "swc-national-" + issued.strftime("%Y%m%d%H%M%z"), "updateDate": issued.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "titleText": "Stevens Weather Center National Forecast", "mainText": text, "redirectionUrl": "https://stevensweathercenter.com/account?section=alexa"}
Path("swc-national.json").write_text(json.dumps([item], indent=2) + "\n")
