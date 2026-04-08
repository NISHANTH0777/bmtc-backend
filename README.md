
# BMTC Route API (GTFS)

This is a simple Flask backend API that reads GTFS CSV files and finds **direct bus routes** between a source and destination stop.

## Folder Structure
```
bmtc_route_api
│
├── app.py
├── requirements.txt
├── gtfs
│   ├── stops.csv
│   ├── routes.csv
│   ├── trips.csv
│   └── stop_times.csv
```

## Setup

1. Install Python (3.9+ recommended).
2. Open the folder in **VS Code**.
3. Install dependencies:

```
pip install -r requirements.txt
```

4. Place your **GTFS CSV files** inside the `gtfs` folder:
- stops.csv
- routes.csv
- trips.csv
- stop_times.csv

5. Run the API:

```
python app.py
```

## Test the API

Open a browser:

```
http://127.0.0.1:5000/find-route?source=Majestic&destination=Whitefield
```

## Output Example

```json
{
  "type": "direct",
  "routes": [
    {
      "bus_number": "401K",
      "route_name": "Majestic - Whitefield",
      "stops_between": [
        "Majestic",
        "KR Puram",
        "ITPL",
        "Whitefield"
      ]
    }
  ]
}
```

## Notes
- This version supports **direct routes only**.
- Transfer routes can be added later using graph algorithms.
