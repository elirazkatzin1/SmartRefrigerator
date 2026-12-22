# SmartRefrigerator

A fridge that keeps its own inventory. Four ESP32-CAM cameras photograph the fridge every time the door
closes. A YOLO11n model recognizes 22 products in the photos, the server updates the inventory, and a
mobile app shows what is in the fridge, sends alerts and builds the shopping list.

```
ESP32-CAM x4  ──HTTP──▶  FastAPI server  ──▶  YOLO11n detector  ──▶  PostgreSQL inventory  ──▶  Expo app
(door sensor on camera 1)                                                          (REST + WebSocket alerts)
```

| Folder | What it is |
|---|---|
| [backend/](backend) | FastAPI server, PostgreSQL, the detector, inventory logic and training scripts (Docker) |
| [fridge-camera-firmware/](fridge-camera-firmware) | ESP32-CAM firmware (PlatformIO, Arduino framework) |
| [mobile-app/](mobile-app) | React Native app (Expo SDK 58, expo-router) |

## Requirements

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- [Node.js](https://nodejs.org/) 20 or later, for the app
- [Expo Go](https://expo.dev/go) on the phone
- VS Code with the [PlatformIO](https://platformio.org/install/ide?install=vscode) extension, only to flash the cameras
- The computer, the phone and the cameras on the same WiFi network

## 1. Run the server

```
cd backend
docker compose up -d
```

This starts PostgreSQL and the server on port 8000. The tables are created on startup. The server
reloads by itself when a Python file changes.

Check that it runs: open http://localhost:8000/docs.

### Download the detector model

The trained model is not in git (it is a 5 MB binary). Download the latest one from the GitHub
releases into `backend/storage/models/detector.pt`:

```
docker compose run --rm --no-deps web python -m scripts.download_detector
docker compose restart web
```

Without it, the photos are saved but every analysis fails with "No trained model".

### Allow the phone and the cameras to reach the server (Windows)

The first time, allow inbound connections on port 8000 in Windows Firewall (PowerShell as administrator):

```
New-NetFirewallRule -DisplayName "SmartRefrigerator backend" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
```

Find the computer's IP address on the WiFi network with `ipconfig` (IPv4 Address). The cameras need it.

### Useful commands

| Command (from `backend/`) | What it does |
|---|---|
| `docker compose logs -f web` | Follow the server log (door events, analyses, inventory updates) |
| `docker compose restart web` | Restart the server, needed after a change to the database tables |
| `docker compose down` | Stop everything. The data stays in the `postgres_data` volume |
| `docker compose run --rm --no-deps web python -m scripts.reanalyze_events --latest 1` | Analyze the latest saved door event again |
| `docker compose run --rm --no-deps web python -m unittest discover tests` | Run the backend tests |

## 2. Run the app

```
cd mobile-app
npm install
npx expo start
```

Scan the QR code with the phone camera (iPhone) or with Expo Go (Android). The app finds the server by
itself: it uses the address of the computer running `npx expo start`, port 8000. To point it at another
server, see [mobile-app/.env.example](mobile-app/.env.example).

If the phone can't load the app, allow port 8081 in Windows Firewall the same way as port 8000.

In Expo Go, alerts pop up only while the app is open. The alert list and the activity history on the
Home screen are always up to date.

## 3. Flash the cameras

Each ESP32-CAM gets the same firmware with its own config.

1. Copy `fridge-camera-firmware/include/config.h.example` to `config.h` (it is git-ignored) and fill in:

   | Setting | Value |
   |---|---|
   | `WIFI_SSID`, `WIFI_PASSWORD` | The home WiFi (2.4 GHz) |
   | `SERVER_URL` | `http://<computer IP>:8000` |
   | `CAMERA_ID` | 1 to 4, different on each camera |
   | `IS_DOOR_MASTER` | `1` only on the camera wired to the door sensor (camera 1), `0` on the others |

2. Connect the board with its USB programmer, open the folder in VS Code and run **PlatformIO: Upload**.
   Set `monitor_port` in `platformio.ini` to the board's COM port.
3. Open **PlatformIO: Serial Monitor** to see it connect to WiFi and send photos.

When the door closes, camera 1 creates an event id, waits 0.7 s for the door to stop moving, tells the
other cameras over ESP-NOW and takes its photo. Each camera uploads its photo with the event id, and
retries if the upload fails.

The server expects 4 cameras (`EXPECTED_CAMERAS` in `backend/docker-compose.yml`). It merges an event
when all 4 photos arrived, or after 15 seconds with the photos it has.

## 4. Train a new model (optional)

The current model is described in [backend/docs/model_evaluation.md](backend/docs/model_evaluation.md)
(test mAP@50 0.93). To train a new one with more photos, run from `backend/`:

1. `docker compose run --rm --no-deps web python -m scripts.annotations prepare`: copies the camera
   photos to label into `storage/to_label`, with `classes.txt`.
2. Label them in [Roboflow](https://roboflow.com) with exactly the class names in `classes.txt`, one box
   per item. Export in YOLO format without resizing and extract it into `storage/roboflow_export`.
3. `docker compose run --rm --no-deps web python -m scripts.annotations import storage/roboflow_export`
4. `docker compose run --rm --no-deps web python -m scripts.split_dataset`: splits into train, val and
   test (70/20/10), keeping each door event in one set and every product in every set.
5. `docker compose run --rm --no-deps web python -m scripts.train_detector --epochs 100`: about 1.5
   hours on CPU. The best weights replace `storage/models/detector.pt`.
6. `docker compose run --rm --no-deps web python -m scripts.evaluate_detector`: writes the report to
   `docs/model_evaluation.md`.

Corrections made in the app (on the door event screen) can be exported as training images with
`scripts.export_corrections`.

To share a model, publish it as a GitHub release whose tag starts with `model` (for example `model-v3`)
with `detector.pt` attached. `download_detector` picks the latest one.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Bind for 0.0.0.0:8000 failed: port is already allocated` | Another program uses port 8000. Find it with `docker ps` and stop it with `docker stop <name>` |
| The app shows "Network request failed" | The server is down, or port 8000 is blocked by the firewall, or the phone is on another network |
| A "camera offline" alert | That camera didn't send a photo on the last door close. Check its power and WiFi signal in the Serial Monitor |
| Products are missing from the inventory | A product is removed only after 2 door closes in a row without seeing it. Products you added by hand are never removed automatically |
| Every analysis fails with "No trained model" | Download the model (section 1) and restart the server |
