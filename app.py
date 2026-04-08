from flask import Flask, request, jsonify
from flask_cors import CORS
import pandas as pd
import logging
import os
from functools import lru_cache
from datetime import datetime
from math import radians, sin, cos, sqrt, atan2

app = Flask(__name__)
CORS(app)

logging.basicConfig(level=logging.INFO)

# -----------------------------------
# LOAD DATA
# -----------------------------------

logging.info("Loading GTFS data...")

stops = pd.read_csv("gtfs/stops.csv")
routes = pd.read_csv("gtfs/routes.csv")
trips = pd.read_csv("gtfs/trips.csv")
stop_times = pd.read_csv("gtfs/stop_times.csv")

stops["stop_name_lower"] = stops["stop_name"].str.lower()

trip_routes = trips.merge(routes, on="route_id")

# -----------------------------------
# INDEXING
# -----------------------------------

logging.info("Building indexes...")

stop_trip_index = stop_times.groupby("stop_id")["trip_id"].apply(set).to_dict()

trip_stop_index = {
    trip: df.sort_values("stop_sequence")[["stop_id", "stop_sequence"]].values.tolist()
    for trip, df in stop_times.groupby("trip_id")
}

# -----------------------------------
# DISTANCE FUNCTION (HAVERSINE)
# -----------------------------------

def calculate_distance(lat1, lon1, lat2, lon2):
    R = 6371  # km

    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)

    a = sin(dlat/2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1-a))

    return R * c


def get_route_distance(stop_ids):
    total_distance = 0

    for i in range(len(stop_ids) - 1):
        s1 = stops[stops["stop_id"] == stop_ids[i]].iloc[0]
        s2 = stops[stops["stop_id"] == stop_ids[i+1]].iloc[0]

        total_distance += calculate_distance(
            s1["stop_lat"], s1["stop_lon"],
            s2["stop_lat"], s2["stop_lon"]
        )

    return round(total_distance, 2)

# -----------------------------------
# BMTC SLAB FARE (DISTANCE BASED)
# -----------------------------------

def calculate_fare(distance_km):
    if distance_km <= 2:
        return 10
    elif distance_km <= 5:
        return 15
    elif distance_km <= 10:
        return 20
    elif distance_km <= 15:
        return 25
    elif distance_km <= 20:
        return 30
    else:
        return 35

# -----------------------------------
# CROWD LEVEL
# -----------------------------------

def get_crowd_level():
    hour = datetime.now().hour

    if 7 <= hour <= 10 or 17 <= hour <= 20:
        return "High"
    elif 11 <= hour <= 16:
        return "Medium"
    else:
        return "Low"

# -----------------------------------
# HELPERS
# -----------------------------------

@lru_cache(maxsize=200)
def find_stop_ids(name):
    matches = stops[stops["stop_name_lower"].str.contains(name.lower(), na=False)]
    return tuple(matches["stop_id"].tolist())


def get_route_info(trip_id):
    data = trip_routes[trip_routes["trip_id"] == trip_id]
    if data.empty:
        return None
    row = data.iloc[0]
    return {
        "bus_number": str(row.get("route_short_name", "")),
        "route_name": row.get("route_long_name", "")
    }


def get_stops_between(trip_id, start_seq, end_seq):
    trip_data = trip_stop_index.get(trip_id, [])

    stop_ids = []
    stop_names = []

    for stop_id, seq in trip_data:
        if start_seq <= seq <= end_seq:
            stop_ids.append(stop_id)
            name = stops[stops["stop_id"] == stop_id]["stop_name"].values[0]
            stop_names.append(name)

    return stop_ids, stop_names

# -----------------------------------
# SEARCH STOP
# -----------------------------------

@app.route("/search-stop")
def search_stop():
    query = request.args.get("query", "").lower()

    if not query:
        return jsonify({"stops": []})

    matches = stops[stops["stop_name_lower"].str.contains(query, na=False)]

    return jsonify({
        "stops": matches["stop_name"].unique().tolist()[:10]
    })

# -----------------------------------
# DIRECT ROUTES (UNIQUE BUS)
# -----------------------------------

def find_direct_routes(source_ids, dest_ids):

    results = []
    seen_buses = set()

    for s in source_ids:
        for d in dest_ids:

            source_trips = stop_trip_index.get(s, set())
            dest_trips = stop_trip_index.get(d, set())

            common_trips = source_trips.intersection(dest_trips)

            for trip in common_trips:

                trip_stops = trip_stop_index.get(trip, [])

                s_seq = None
                d_seq = None

                for stop_id, seq in trip_stops:
                    if stop_id == s:
                        s_seq = seq
                    if stop_id == d:
                        d_seq = seq

                if s_seq is None or d_seq is None or s_seq >= d_seq:
                    continue

                route_info = get_route_info(trip)
                if not route_info:
                    continue

                bus_number = route_info["bus_number"]

                if bus_number in seen_buses:
                    continue

                seen_buses.add(bus_number)

                stop_ids, stop_names = get_stops_between(trip, s_seq, d_seq)

                distance_km = get_route_distance(stop_ids)
                fare = calculate_fare(distance_km)

                results.append({
                    "bus_number": bus_number,
                    "route_name": route_info["route_name"],
                    "stops_between": stop_names,
                    "total_stops": len(stop_names),
                    "distance_km": distance_km,
                    "fare": fare,
                    "crowd_level": get_crowd_level()
                })

                if len(results) >= 4:
                    return results

    return results

# -----------------------------------
# TRANSFER ROUTES
# -----------------------------------

def find_transfer_routes(source_ids, dest_ids):

    results = []

    for s in source_ids:
        first_trips = stop_trip_index.get(s, set())

        for trip1 in first_trips:

            trip1_stops = trip_stop_index.get(trip1, [])
            s_seq = next((seq for stop, seq in trip1_stops if stop == s), None)

            if s_seq is None:
                continue

            for transfer_stop, transfer_seq in trip1_stops:

                if transfer_seq <= s_seq:
                    continue

                second_trips = stop_trip_index.get(transfer_stop, set())

                for trip2 in second_trips:

                    trip2_stops = trip_stop_index.get(trip2, [])

                    for d in dest_ids:

                        d_seq = next((seq for stop, seq in trip2_stops if stop == d), None)
                        if d_seq is None:
                            continue

                        transfer_seq2 = next(
                            (seq for stop, seq in trip2_stops if stop == transfer_stop),
                            None
                        )

                        if transfer_seq2 is None or transfer_seq2 >= d_seq:
                            continue

                        route1 = get_route_info(trip1)
                        route2 = get_route_info(trip2)

                        if not route1 or not route2:
                            continue

                        stop_ids1, stops1 = get_stops_between(trip1, s_seq, transfer_seq)
                        stop_ids2, stops2 = get_stops_between(trip2, transfer_seq2, d_seq)

                        distance = get_route_distance(stop_ids1) + get_route_distance(stop_ids2)
                        fare = calculate_fare(distance)

                        transfer_name = stops[
                            stops["stop_id"] == transfer_stop
                        ]["stop_name"].values[0]

                        results.append({
                            "transfer_stop": transfer_name,
                            "total_distance_km": round(distance, 2),
                            "total_fare": fare,
                            "crowd_level": get_crowd_level(),
                            "bus1": {
                                "bus_number": route1["bus_number"],
                                "route_name": route1["route_name"],
                                "stops": stops1
                            },
                            "bus2": {
                                "bus_number": route2["bus_number"],
                                "route_name": route2["route_name"],
                                "stops": stops2
                            }
                        })

                        if len(results) >= 4:
                            return results

    return results

# -----------------------------------
# MAIN ROUTE API
# -----------------------------------

@app.route("/find-route")
def find_route():

    try:
        source = request.args.get("source")
        destination = request.args.get("destination")

        if not source or not destination:
            return jsonify({"error": "Missing parameters"}), 400

        source_ids = find_stop_ids(source)
        dest_ids = find_stop_ids(destination)

        if not source_ids or not dest_ids:
            return jsonify({"error": "Stop not found"}), 404

        direct_routes = find_direct_routes(source_ids, dest_ids)

        if direct_routes:
            return jsonify({
                "status": "success",
                "type": "direct",
                "count": len(direct_routes),
                "routes": direct_routes
            })

        transfer_routes = find_transfer_routes(source_ids, dest_ids)

        if transfer_routes:
            return jsonify({
                "status": "success",
                "type": "transfer",
                "count": len(transfer_routes),
                "routes": transfer_routes
            })

        return jsonify({
            "status": "success",
            "type": "no_route",
            "routes": []
        })

    except Exception as e:
        logging.error(str(e))
        return jsonify({"error": "Internal server error"}), 500


# -----------------------------------

@app.route("/")
def home():
    return {
        "message": "BMTC Route Finder API is running 🚀",
        "endpoints": {
            "search_stop": "/search-stop?query=majestic",
            "find_route": "/find-route?source=Majestic&destination=BTM"
        }
    }

# -----------------------------------

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000))))