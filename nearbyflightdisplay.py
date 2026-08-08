# ==================================================
# nearby flight display Mini – Single Flight
# Interstate 75W + 64x32 HUB75 + MicroPython
# OpenSky + UTC Clock + METAR Flight Category
# ==================================================

import network
import urequests
import time
import gc
import math
import ubinascii
import ntptime

from interstate75 import Interstate75
from picographics import DISPLAY_INTERSTATE75_64X32

# ==================================================
# USER SETTINGS
# ==================================================

WIFI_SSID = "ssid"
WIFI_PASSWORD = "password"

# OpenSky credentials
OPENSKY_USER = "userid"
OPENSKY_PASS = "password"

# Your location
LAT = 28.429
LON = -81.309

# METAR airport
METAR_STATION = "KMCO" #put an airport near your house

# Bounding box size
BOX_DEG = 0.15

# Refresh interval
UPDATE_SECONDS = 60

# ==================================================
# DISPLAY SETUP
# ==================================================

print("DISPLAY INIT")

i75 = Interstate75(display=DISPLAY_INTERSTATE75_64X32)
graphics = i75.display

WIDTH, HEIGHT = graphics.get_bounds()

graphics.set_font("bitmap8")

BLACK   = graphics.create_pen(0, 0, 0)
WHITE   = graphics.create_pen(255, 255, 255)
CYAN    = graphics.create_pen(0, 255, 255)
RED     = graphics.create_pen(255, 0, 0)

GREEN   = graphics.create_pen(0, 255, 0)
BLUE    = graphics.create_pen(0, 100, 255)
MAGENTA = graphics.create_pen(255, 0, 255)

# ==================================================
# HEADING ARROW
# ==================================================

def heading_arrow(h):
    arrows = ["↑","↗","→","↘","↓","↙","←","↖"]
    return arrows[int((h + 22.5) // 45) % 8]

# ==================================================
# DISPLAY MESSAGE HELPER
# ==================================================

def show(msg, pen=WHITE, y=12):

    graphics.set_pen(BLACK)
    graphics.clear()

    graphics.set_pen(pen)

    graphics.text(
        msg,
        0,
        y,
        WIDTH,
        scale=1
    )

    i75.update()

# ==================================================
# METAR FLIGHT CATEGORY
# ==================================================

def get_flight_category():

    try:

        metar_url = (
            "https://aviationweather.gov/api/data/metar"
            "?ids={}&format=json".format(METAR_STATION)
        )

        r = urequests.get(metar_url)

        data = r.json()

        r.close()

        if not data or len(data) == 0:
            return WHITE

        m = data[0]

        # Visibility
        try:
            vis = float(m.get("visib", 10))
        except:
            vis = 10

        # Ceiling
        ceiling = 99999

        clouds = m.get("clouds", [])

        for c in clouds:

            cover = c.get("cover", "")

            if cover in ["BKN", "OVC", "VV"]:

                base = c.get("base")

                if base:
                    ceiling = min(
                        ceiling,
                        int(base)
                    )

        print("METAR VIS:", vis)
        print("METAR CEIL:", ceiling)

        # LIFR
        if ceiling < 500 or vis < 1:
            return MAGENTA

        # IFR
        elif ceiling < 1000 or vis < 3:
            return RED

        # MVFR
        elif ceiling <= 3000 or vis <= 5:
            return BLUE

        # VFR
        else:
            return GREEN

    except Exception as e:

        print("METAR FAIL:", e)

        return WHITE

# ==================================================
# WIFI CONNECT
# ==================================================

print("WIFI CONNECT")

show("WIFI CONNECT", CYAN)

wlan = network.WLAN(network.STA_IF)

wlan.active(True)

# Disable WiFi power save
wlan.config(pm=0xa11140)

wlan.connect(
    WIFI_SSID,
    WIFI_PASSWORD
)

start = time.time()

while not wlan.isconnected():

    if time.time() - start > 20:

        print("WIFI FAIL")

        show("WIFI FAIL", RED)

        raise RuntimeError("WiFi failed")

    time.sleep(0.25)

print("WIFI OK")
print(wlan.ifconfig())

show("WIFI OK", CYAN)

time.sleep(1)

# ==================================================
# NTP TIME SYNC
# ==================================================

print("SYNC TIME")

try:

    ntptime.settime()

    print("TIME SYNC OK")

except Exception as e:

    print("NTP FAIL:", e)

# ==================================================
# TEST INTERNET
# ==================================================

print("HTTP TEST")

try:

    r = urequests.get(
        "http://httpbin.org/ip"
    )

    print("HTTP OK")
    print(r.text)

    r.close()

    show("HTTP OK", CYAN)

except Exception as e:

    print("HTTP FAIL")
    print(e)

    show("HTTP FAIL", RED)

    raise

time.sleep(1)

# ==================================================
# OPENSKY URL
# ==================================================

URL = (
    "https://opensky-network.org/api/states/all"
    f"?lamin={LAT-BOX_DEG}"
    f"&lamax={LAT+BOX_DEG}"
    f"&lomin={LON-BOX_DEG}"
    f"&lomax={LON+BOX_DEG}"
)

# ==================================================
# AUTH HEADER
# ==================================================

auth = "{}:{}".format(
    OPENSKY_USER,
    OPENSKY_PASS
)

auth_b64 = ubinascii.b2a_base64(
    auth.encode()
).decode().strip()

HEADERS = {
    "Authorization": "Basic " + auth_b64
}

print("OPENSKY READY")

show("READY", CYAN)

time.sleep(1)

# ==================================================
# MAIN LOOP
# ==================================================

while True:

    try:

        print("========================")
        print("FETCHING OPENSKY")
        print("========================")

        gc.collect()

        # --------------------------------------------------
        # OPENSKY REQUEST
        # --------------------------------------------------

        r = urequests.get(
            URL,
            headers=HEADERS
        )

        print("HTTP STATUS:", r.status_code)

        if r.status_code != 200:

            graphics.set_pen(BLACK)
            graphics.clear()

            graphics.set_pen(RED)

            graphics.text(
                "ERR {}".format(r.status_code),
                0,
                12,
                WIDTH,
                scale=1
            )

            i75.update()

            print("SERVER RESPONSE:")
            print(r.text)

            r.close()

            time.sleep(UPDATE_SECONDS)

            continue

        # --------------------------------------------------
        # PARSE JSON
        # --------------------------------------------------

        data = r.json()

        r.close()

        states = data.get("states", [])

        print("STATES FOUND:", len(states))

        # --------------------------------------------------
        # METAR FLIGHT CATEGORY
        # --------------------------------------------------

        clock_color = get_flight_category()

        # --------------------------------------------------
        # FIND NEAREST FLIGHT
        # --------------------------------------------------

        nearest = None
        nearest_dist = 999999

        for s in states:

            try:

                callsign = (s[1] or "").strip()

                lon = s[5]
                lat = s[6]

                alt_m = s[7]
                spd_ms = s[9]
                hdg = s[10]

                if (
                    callsign and
                    lon is not None and
                    lat is not None and
                    alt_m is not None and
                    spd_ms is not None and
                    hdg is not None
                ):

                    dlat = lat - LAT
                    dlon = lon - LON

                    dist = math.sqrt(
                        dlat * dlat +
                        dlon * dlon
                    )

                    if dist < nearest_dist:

                        nearest_dist = dist

                        nearest = (
                            callsign,
                            int(alt_m * 3.28084),
                            int(spd_ms * 1.94384),
                            int(hdg)
                        )

            except Exception as e:

                print("BAD STATE:", e)

        # --------------------------------------------------
        # DRAW SCREEN
        # --------------------------------------------------

        graphics.set_pen(BLACK)
        graphics.clear()

        if nearest:

            cs, alt, spd, hdg = nearest

            print("DISPLAYING:")
            print(cs, alt, spd, hdg)

            # --------------------------------------------------
            # UTC CLOCK
            # --------------------------------------------------

            t = time.gmtime()

            utc_clock = "{:02d}:{:02d}Z".format(
                t[3],
                t[4]
            )

            graphics.set_font("bitmap6")

            graphics.set_pen(clock_color)

            graphics.text(
                utc_clock,
                38,
                0,
                WIDTH,
                scale=1
            )

            # --------------------------------------------------
            # AIRCRAFT TEXT
            # --------------------------------------------------

            graphics.set_font("bitmap8")

            graphics.set_pen(WHITE)

            # Callsign
            graphics.text(
                cs[:8],
                0,
                0,
                WIDTH,
                scale=1
            )

            # Altitude
            graphics.text(
                "{}".format(alt),
                0,
                10,
                WIDTH,
                scale=1
            )

            graphics.text(
                "FT",
                30,
                10,
                WIDTH,
                scale=1
            )

            # Speed
            graphics.text(
                "{}".format(spd),
                0,
                20,
                WIDTH,
                scale=1
            )

            graphics.text(
                "KT",
                14,
                20,
                WIDTH,
                scale=1
            )

            # Heading
            graphics.text(
                "HDG:{:03d}".format(hdg),
                30,
                20,
                WIDTH,
                scale=1
            )

        else:

            print("NO FLIGHTS")

            graphics.set_pen(RED)

            graphics.text(
                "NO FLIGHTS",
                0,
                12,
                WIDTH,
                scale=1
            )

        # --------------------------------------------------
        # UPDATE DISPLAY
        # --------------------------------------------------

        i75.update()

        print("DISPLAY UPDATED")

    except Exception as e:

        print("========================")
        print("ERROR")
        print("========================")

        print(e)

        graphics.set_pen(BLACK)
        graphics.clear()

        graphics.set_pen(RED)

        graphics.text(
            "API ERROR",
            0,
            12,
            WIDTH,
            scale=1
        )

        i75.update()

    # ------------------------------------------------------
    # WAIT
    # ------------------------------------------------------

    time.sleep(UPDATE_SECONDS)
