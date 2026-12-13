"""Analyze ThingSpeak fill history and expose a local API for Node-RED."""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pandas as pd
import requests
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

MIN_SAMPLES = 5
MIN_SPAN_MINUTES = 5
FIT_WINDOW_MINUTES = 60
STALE_AFTER_SECONDS = 180
RESET_DROP_POINTS = 20
MAX_GAP_MINUTES = 30
MIN_R2 = 0.6
MAX_FORECAST_HOURS = 12
MIN_ANOMALY_SAMPLES = 20


def iso_utc(value: pd.Timestamp) -> str:
    return value.isoformat().replace("+00:00", "Z")


def clean_history(feeds: list, now: pd.Timestamp, hours: int) -> tuple[pd.DataFrame, dict]:
    """Validate timestamps and fill values, preserve the last duplicate timestamp."""
    rows = [
        {
            "time": item.get("created_at"),
            "fill": None if isinstance(item.get("field3"), bool) else item.get("field3"),
        }
        for item in feeds
        if isinstance(item, dict)
    ]
    frame = pd.DataFrame(rows, columns=["time", "fill"])
    frame["time"] = pd.to_datetime(frame["time"], utc=True, errors="coerce", format="mixed")
    frame["fill"] = pd.to_numeric(frame["fill"], errors="coerce")
    valid = (
        frame["time"].notna()
        & frame["fill"].between(0, 100)
        & np.isfinite(frame["fill"])
    )
    invalid_count = len(feeds) - len(rows) + int((~valid).sum())
    frame = frame.loc[valid].copy()
    in_range = frame["time"].between(now - pd.Timedelta(hours=hours), now)
    outside_count = int((~in_range).sum())
    frame = frame.loc[in_range].sort_values("time", kind="stable")
    before = len(frame)
    frame = frame.drop_duplicates("time", keep="last").reset_index(drop=True)
    quality = {
        "received": len(feeds),
        "invalid": invalid_count,
        "outside_window": outside_count,
        "duplicates": before - len(frame),
        "valid": len(frame),
        "at_api_record_limit": len(feeds) >= 8000,
    }
    return frame, quality


def find_anomalies(frame: pd.DataFrame, resets: pd.Series) -> tuple[pd.Series, dict]:
    """Combine Isolation Forest with a material-change threshold to flag candidates."""
    flags = pd.Series(False, index=frame.index)
    delta = frame["fill"].diff()
    elapsed = frame["time"].diff().dt.total_seconds().div(60)
    median = frame.groupby(resets.cumsum())["fill"].transform(
        lambda values: values.rolling(5, min_periods=1).median()
    )
    features = pd.DataFrame({
        "delta_points": delta,
        "rate_points_minute": delta.div(elapsed),
        "median_deviation": frame["fill"] - median,
    })
    usable = features.notna().all(axis=1) & ~resets
    eligible = features.loc[usable]
    output = {
        "method": "IsolationForest + material-change threshold",
        "status": "insufficient_data",
        "required_samples": MIN_ANOMALY_SAMPLES,
        "count": 0,
        "recent": [],
    }
    if len(eligible) < MIN_ANOMALY_SAMPLES:
        return flags, output

    model = IsolationForest(n_estimators=100, contamination="auto", random_state=42, n_jobs=1)
    isolated = model.fit_predict(eligible) == -1
    # A new plateau can differ from the lagging rolling median while being
    # unchanged from the previous reading. Flag a material transition itself.
    material = eligible["delta_points"].abs().ge(10)
    flags.loc[eligible.index] = isolated & material
    scores = pd.Series(model.decision_function(eligible), index=eligible.index)
    output["status"] = "ready"
    output["count"] = int(flags.sum())
    output["recent"] = [
        {
            "at": iso_utc(frame.loc[index, "time"]),
            "fill_percent": float(frame.loc[index, "fill"]),
            "delta_points": float(delta.loc[index]),
            "score": round(float(scores.loc[index]), 4),
        }
        for index in frame.index[flags][-20:]
    ]
    return flags, output


def analyze_history(feeds: list, *, hours: int = 24, now=None) -> dict:
    """Train on the latest uninterrupted filling cycle and recent valid samples."""
    if hours not in (1, 6, 24):
        raise ValueError("hours must be 1, 6 or 24")
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    if now.tzinfo is None:
        raise ValueError("now must include a timezone")
    now = now.tz_convert("UTC")
    frame, quality = clean_history(feeds, now, hours)
    result = {
        "source": "thingspeak",
        "generated_at": iso_utc(now),
        "hours": hours,
        "quality": quality,
        "latest": None,
        "model": {"method": "LinearRegression", "training_samples": 0},
        "anomalies": {"status": "insufficient_data", "count": 0, "recent": []},
        "possible_emptying": {"count": 0, "last_at": None},
        "forecast": {
            "status": "insufficient_data",
            "message": "Chưa có dữ liệu độ đầy hợp lệ trong khoảng đã chọn.",
            "rate_points_per_hour": None,
            "minutes_until_full": None,
            "full_at": None,
        },
        "policy": {
            "minimum_samples": MIN_SAMPLES,
            "minimum_span_minutes": MIN_SPAN_MINUTES,
            "fit_window_minutes": FIT_WINDOW_MINUTES,
            "stale_after_seconds": STALE_AFTER_SECONDS,
            "reset_drop_points": RESET_DROP_POINTS,
            "minimum_r2": MIN_R2,
            "max_forecast_hours": MAX_FORECAST_HOURS,
        },
    }
    forecast = result["forecast"]
    if frame.empty:
        return result

    last = frame.iloc[-1]
    age = max(0.0, (now - last["time"]).total_seconds())
    result["latest"] = {
        "at": iso_utc(last["time"]),
        "fill_percent": float(last["fill"]),
        "age_seconds": round(age, 1),
    }

    resets = frame["fill"].diff().le(-RESET_DROP_POINTS)
    gaps = frame["time"].diff().gt(pd.Timedelta(minutes=MAX_GAP_MINUTES))
    if resets.any():
        result["possible_emptying"] = {
            "count": int(resets.sum()),
            "last_at": iso_utc(frame.loc[resets, "time"].iloc[-1]),
        }
    flags, result["anomalies"] = find_anomalies(frame, resets | gaps)
    boundaries = frame.index[resets | gaps]
    cycle_start = int(boundaries[-1]) if len(boundaries) else 0
    cycle = frame.loc[cycle_start:].copy()
    cycle = cycle.loc[cycle["time"] >= last["time"] - pd.Timedelta(minutes=FIT_WINDOW_MINUTES)]
    training = cycle.loc[~flags.loc[cycle.index]]
    result["model"]["training_samples"] = len(training)
    result["model"]["cycle_start_at"] = iso_utc(frame.loc[cycle_start, "time"])

    if age > STALE_AFTER_SECONDS:
        forecast.update(status="stale_data", message="Dữ liệu đã cũ hơn 3 phút. Chạy lại thiết bị rồi cập nhật phân tích.")
        return result
    if float(last["fill"]) >= 100 and not bool(flags.iloc[-1]):
        forecast.update(status="already_full", message="Lần đo mới nhất cho thấy thùng đã đầy.",
                        minutes_until_full=0.0, full_at=iso_utc(last["time"]))
        return result
    span = (training["time"].iloc[-1] - training["time"].iloc[0]).total_seconds() / 60 if len(training) else 0
    result["model"]["span_minutes"] = round(span, 2)
    if len(training) < MIN_SAMPLES or span < MIN_SPAN_MINUTES:
        forecast.update(message="Cần ít nhất 5 mẫu trải dài 5 phút trong chu kỳ gần nhất.")
        return result

    origin = training["time"].iloc[0]
    x = (training["time"] - origin).dt.total_seconds().to_numpy().reshape(-1, 1) / 60
    y = training["fill"].to_numpy(dtype=float)
    model = LinearRegression().fit(x, y)
    slope = float(model.coef_[0])
    rate = slope * 60
    forecast["rate_points_per_hour"] = round(rate, 3)
    result["model"]["r2_fit"] = round(float(model.score(x, y)), 4)
    result["model"]["holdout_mae_points"] = None

    if len(training) >= 10:
        split = max(MIN_SAMPLES, int(len(training) * 0.8))
        validation_model = LinearRegression().fit(x[:split], y[:split])
        result["model"]["holdout_mae_points"] = round(
            float(mean_absolute_error(y[split:], validation_model.predict(x[split:]))), 3
        )

    if bool(flags.iloc[-1]):
        forecast.update(status="unreliable", message="Mẫu mới nhất có dấu hiệu bất thường. Cần thêm dữ liệu để dự đoán.")
        return result

    if slope <= 0.001 or float(np.ptp(y)) < 2:
        forecast.update(status="flat_or_decreasing", message="Mức đầy chưa có xu hướng tăng rõ để dự đoán thời điểm đầy.")
        return result
    if result["model"]["r2_fit"] < MIN_R2:
        forecast.update(status="unreliable", message="Xu hướng biến động mạnh, mô hình chưa khớp đủ tốt để dự đoán.")
        return result

    minutes = (100 - float(last["fill"])) / slope
    full_at = last["time"] + pd.Timedelta(minutes=minutes)
    if minutes > MAX_FORECAST_HOURS * 60:
        forecast.update(status="forecast_too_far", message="Ước lượng vượt quá 12 giờ. Cần thêm dữ liệu gần đây.")
        return result
    if full_at <= now:
        forecast.update(status="unreliable", message="Ước lượng đã đi qua thời điểm hiện tại. Cần bản ghi mới.")
        return result
    forecast.update(
        status="ready",
        message="Ước lượng nếu tốc độ tăng gần đây tiếp tục được duy trì.",
        minutes_until_full=round((full_at - now).total_seconds() / 60, 1),
        full_at=iso_utc(full_at),
    )
    return result



DEMO_SCENARIOS = {
    "increasing": "Độ đầy tăng đều từ 20% đến 60%",
    "flat": "Độ đầy giữ nguyên ở 40%",
    "anomaly": "Độ đầy tăng đều, xen một mẫu tăng đột ngột lên 85%",
}


def generate_demo_history(scenario: str, *, now=None) -> list:
    """Generate labeled in-memory fixtures with fresh, evenly spaced timestamps."""
    if scenario not in DEMO_SCENARIOS:
        raise ValueError("Unknown demo scenario")
    end = pd.Timestamp(now or datetime.now(timezone.utc))
    if end.tzinfo is None:
        raise ValueError("now must include a timezone")
    end = end.tz_convert("UTC")
    timestamps = pd.date_range(end=end, periods=41, freq="min")
    values = [40.0] * 41 if scenario == "flat" else [float(20 + i) for i in range(41)]
    if scenario == "anomaly":
        values[20] = 85.0
    return [
        {"created_at": iso_utc(at), "field3": value}
        for at, value in zip(timestamps, values)
    ]


def fetch_history(channel: str, read_key: str, hours: int) -> list:
    params = {"minutes": hours * 60, "results": 8000}
    if read_key:
        params["api_key"] = read_key
    response = requests.get(
        f"https://api.thingspeak.com/channels/{channel}/feeds.json",
        params=params, timeout=(5, 15),
    )
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or not isinstance(body.get("feeds"), list):
        raise ValueError("ThingSpeak returned an invalid feed")
    return body["feeds"]


class AnalysisServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, channel: str, read_key: str, *, demo_scenario: str | None = None):
        super().__init__(address, AnalysisHandler)
        self.channel = channel
        self.read_key = read_key
        self.demo_scenario = demo_scenario
        self.cache = {}
        self.analysis_lock = threading.Lock()

    def analyze(self, hours: int):
        with self.analysis_lock:
            cached = self.cache.get(hours)
            if cached and time.monotonic() - cached[0] < 15:
                return cached[1]
            if self.demo_scenario:
                feeds = generate_demo_history(self.demo_scenario)
            else:
                feeds = fetch_history(self.channel, self.read_key, hours)
            result = analyze_history(feeds, hours=hours)
            if self.demo_scenario:
                result["source"] = "demo"
                result["demo_scenario"] = self.demo_scenario
                result["demo_description"] = DEMO_SCENARIOS[self.demo_scenario]
            self.cache[hours] = (time.monotonic(), result)
            return result


class AnalysisHandler(BaseHTTPRequestHandler):
    def send_json(self, status: int, value: dict):
        payload = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        request = urlsplit(self.path)
        if request.path == "/health":
            self.send_json(200, {"status": "ok", "service": "smartbin-analytics",
                                 "source": "demo" if self.server.demo_scenario else "thingspeak"})
            return
        if request.path != "/predict":
            self.send_json(404, {"error": "Endpoint không tồn tại."})
            return
        try:
            hours = int(parse_qs(request.query).get("hours", ["24"])[0])
        except ValueError:
            hours = 0
        if hours not in (1, 6, 24):
            self.send_json(400, {"error": "hours phải là 1, 6 hoặc 24."})
            return
        try:
            result = self.server.analyze(hours)
        except requests.RequestException:
            self.send_json(502, {"error": "Không đọc được ThingSpeak. Kiểm tra Internet, Channel ID và Read API Key."})
        except (ValueError, TypeError):
            self.send_json(502, {"error": "Dữ liệu ThingSpeak chưa hợp lệ. Kiểm tra channel và field3."})
        except Exception:
            self.send_json(500, {"error": "Phân tích gặp lỗi nội bộ. Kiểm tra dịch vụ Python."})
        else:
            self.send_json(200, result)

    def log_message(self, format, *args):
        # Request URLs contain only the selected window, keys remain server-side.
        print(f"HTTP {args[0]} -> {args[1]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Smart Waste Bin Python analytics")
    parser.add_argument("--port", type=int, default=5001)
    parser.add_argument("--demo", action="store_true", help="Generate clearly labeled demo history in memory")
    parser.add_argument("--scenario", choices=tuple(DEMO_SCENARIOS), default="increasing",
                        help="Dataset for --demo: increasing, flat or anomaly")
    args = parser.parse_args()
    channel = os.environ.get("THINGSPEAK_CHANNEL_ID", "").strip()
    read_key = os.environ.get("THINGSPEAK_READ_API_KEY", "").strip()
    if not args.demo and not channel.isdecimal():
        parser.error("Đặt THINGSPEAK_CHANNEL_ID bằng Channel ID của nhóm.")
    server = AnalysisServer(("127.0.0.1", args.port), channel, read_key,
                            demo_scenario=args.scenario if args.demo else None)
    print(f"Smartbin analytics running at http://127.0.0.1:{args.port}", flush=True)
    if args.demo:
        print("[DEMO] " + DEMO_SCENARIOS[args.scenario] + " — dữ liệu mô phỏng trong bộ nhớ", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
