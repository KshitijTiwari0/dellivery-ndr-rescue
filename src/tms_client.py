import hashlib
import time
from typing import Any, Dict, Optional
import httpx

BASE_URL = "https://d2fx6o52qv8n2b.cloudfront.net"


class RateLimiter:
    def __init__(self, max_per_minute: int = 30):
        self.min_interval = 60.0 / max_per_minute
        self._last_call = 0.0

    def wait(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_call
        if elapsed < self.min_interval:
            time.sleep(self.min_interval - elapsed)
        self._last_call = time.monotonic()


def make_idempotency_key(*parts: str) -> str:
    raw = "|".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class TMSClient:
    def __init__(self, api_key: str, base_url: str = BASE_URL, max_retries: int = 4):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.limiter = RateLimiter(max_per_minute=30)
        self.client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=15.0,
        )

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        headers: Dict[str, str] = {}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        backoff = 0.5
        for attempt in range(self.max_retries + 1):
            self.limiter.wait()
            try:
                resp = self.client.request(
                    method, path, params=params, json=json, headers=headers
                )
                if resp.status_code == 429:
                    if attempt == self.max_retries:
                        resp.raise_for_status()
                    retry_after = float(resp.headers.get("Retry-After", backoff))
                    time.sleep(retry_after)
                    continue
                if resp.status_code >= 500:
                    if attempt == self.max_retries:
                        resp.raise_for_status()
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                resp.raise_for_status()
                return resp.json() if resp.content else {}
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt == self.max_retries:
                    raise
                time.sleep(backoff)
                backoff *= 2
        raise RuntimeError("Unreachable retry state")

    def list_ndrs(self, status: str = "open", page: int = 1, per_page: int = 50) -> Dict[str, Any]:
        return self._request(
            "GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page}
        )

    def get_ndr_by_awb(self, awb: str) -> Dict[str, Any]:
        return self._request("GET", "/v1/ndr", params={"awb": awb})

    def get_shipment(self, awb: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/shipments/{awb}")

    def check_pincode(self, pincode: str) -> Dict[str, Any]:
        return self._request("GET", f"/v1/pincodes/{pincode}")

    def schedule_reattempt(
        self, awb: str, ndr_id: str, date: str, slot: str, note: str = "Rescheduled via WhatsApp NDR agent"
    ) -> Dict[str, Any]:
        key = make_idempotency_key("reattempt", awb, ndr_id, date, slot)
        return self._request(
            "POST",
            f"/v1/shipments/{awb}/reattempt",
            json={"date": date, "slot": slot, "note": note},
            idempotency_key=key,
        )

    def update_address(
        self, awb: str, ndr_id: str, house_number: str, landmark: str, pincode: str, city: str = ""
    ) -> Dict[str, Any]:
        key = make_idempotency_key("address", awb, ndr_id, house_number, landmark, pincode)
        return self._request(
            "POST",
            f"/v1/shipments/{awb}/address",
            json={"line1": house_number, "landmark": landmark, "city": city, "pincode": pincode},
            idempotency_key=key,
        )

    def switch_cod_to_prepaid(self, awb: str, ndr_id: str) -> Dict[str, Any]:
        key = make_idempotency_key("prepaid", awb, ndr_id)
        return self._request(
            "POST",
            f"/v1/shipments/{awb}/payment-mode",
            json={"mode": "prepaid"},
            idempotency_key=key,
        )

    def confirm_rto(self, awb: str, ndr_id: str, reason: str = "customer_refused") -> Dict[str, Any]:
        key = make_idempotency_key("rto", awb, ndr_id, reason)
        return self._request(
            "POST",
            f"/v1/shipments/{awb}/rto",
            json={"reason": reason},
            idempotency_key=key,
        )

    def opt_out(self, awb: str, phone: str = "") -> Dict[str, Any]:
        key = make_idempotency_key("optout", awb)
        return self._request("POST", f"/v1/shipments/{awb}/opt-out", json={}, idempotency_key=key)