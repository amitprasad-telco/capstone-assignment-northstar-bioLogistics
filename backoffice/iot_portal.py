"""Pretend IoT cold-chain logger portal."""
from .audit import service
from .base import System, require_str
from .errors import NotFound


class IoTPortal(System):
    SYSTEM = "iot_portal"

    @service("READ")
    def get_sensor_log(self, sensor_log_id):
        return self._get(self._data.sensor_logs, sensor_log_id, "sensor log")

    @service("READ")
    def find_log_by_shipment(self, shipment_id):
        shipment_id = require_str("shipment_id", shipment_id)
        for log in self._data.sensor_logs.values():
            if log["shipment_id"] == shipment_id:
                return log
        raise NotFound(f"no sensor log for shipment {shipment_id}")
