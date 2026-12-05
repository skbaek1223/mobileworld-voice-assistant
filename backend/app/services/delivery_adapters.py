"""배달 어댑터 (소유: delivery-integration-engineer, T026).

실제 배달대행사 API 에 접근할 권한·계약이 없다. 그래서 여기 있는 것은 **테스트 배달 어댑터 하나뿐**이고,
어떤 외부 서버에도 연결하지 않는다(실제 배달이 일어나지 않는다). 공식 API 연결은 CEO 승인·계약 뒤의 일이다.

공통 모양(기존 v5 `adapters.py` 의 create_order/get_status/cancel_order 를 이어 씀):
    request(order) -> {"external_ref"}        배달 요청
    status(delivery) -> {"status"}            지금 배달 상태 조회
    cancel(delivery) -> {"ok"}                배달 요청 취소
테스트 어댑터만 사람이(또는 데모 자동 진행이) 배달 단계를 손으로 넘기는 `advance(delivery, to)` 가 더 있다.
연결 오류·배달 불가 지역은 AdapterError(kind) 로 알린다. 호출 기록(delivery_adapter_calls)은 services/delivery.py 가 남긴다.
"""
from __future__ import annotations

import os
import secrets

NOTICE = "테스트 배달이에요. 실제로 배달되지 않아요."
DELIVERY_STATUSES = ("requested", "assigned", "picked_up", "delivered", "failed", "canceled")


class AdapterError(Exception):
    """kind: connection_error(연결 오류) | out_of_service_area(배달 불가 지역) | rejected(어댑터가 거절)"""

    def __init__(self, kind: str, message: str):
        super().__init__(kind)
        self.kind, self.message = kind, message


class DeliveryAdapter:
    id = ""
    label = ""
    is_test = True

    def available(self) -> bool:
        raise NotImplementedError

    def request(self, order: dict) -> dict:
        raise NotImplementedError

    def status(self, delivery: dict) -> dict:
        raise NotImplementedError

    def cancel(self, delivery: dict) -> dict:
        raise NotImplementedError


class TestDeliveryAdapter(DeliveryAdapter):
    """테스트 배달 어댑터. 상태는 우리 DB 의 deliveries 줄이 전부다(밖에 상대 서버가 없다).

    배달 가능 지역 = 우리 서비스 지역(주소의 service_area_id 가 있음).
    연결 오류 흉내: `simulate_failure("request", times=1)` (테스트용) 또는 환경 변수 `BM_TEST_DELIVERY_OUTAGE=1`(전부 연결 오류).
    """
    __test__ = False          # pytest 가 테스트 클래스로 모으지 않게
    id = "test"
    label = "테스트 배달 어댑터"
    is_test = True

    # 단계 넘기기: 테스트 어댑터에서 허용하는 배달 상태 이동
    MOVES = {
        "requested": ("assigned", "failed", "canceled"),
        "assigned": ("picked_up", "failed", "canceled"),
        "picked_up": ("delivered", "failed"),
        "failed": ("requested",),            # 다시 요청
    }

    def __init__(self):
        self._fail: dict[str, list[str]] = {}

    # ---- 테스트·시연용 고장 흉내
    def simulate_failure(self, op: str, times: int = 1, kind: str = "connection_error") -> None:
        self._fail.setdefault(op, []).extend([kind] * times)

    def reset(self) -> None:
        self._fail.clear()

    def _outage(self) -> bool:
        return os.environ.get("BM_TEST_DELIVERY_OUTAGE", "") == "1"

    def _maybe_fail(self, op: str) -> None:
        if self._outage():
            raise AdapterError("connection_error", "테스트 배달 어댑터에 연결하지 못했어요(연결 오류 흉내)")
        q = self._fail.get(op)
        if q:
            kind = q.pop(0)
            raise AdapterError(kind, "테스트 배달 어댑터에 연결하지 못했어요(연결 오류 흉내)" if kind == "connection_error"
                               else "테스트 배달 어댑터가 요청을 받지 않았어요")

    # ---- 공통 모양
    def available(self) -> bool:
        return not self._outage()

    def request(self, order: dict) -> dict:
        self._maybe_fail("request")
        if not order.get("in_service_area"):
            raise AdapterError("out_of_service_area", "배달할 수 없는 지역이에요(서비스 준비 지역)")
        return {"external_ref": "TEST-DLV-" + secrets.token_hex(5).upper(), "status": "requested"}

    def status(self, delivery: dict) -> dict:
        self._maybe_fail("status")
        return {"status": delivery["status"]}

    def cancel(self, delivery: dict) -> dict:
        self._maybe_fail("cancel")
        if delivery["status"] in ("delivered", "canceled"):
            return {"ok": False}
        return {"ok": True, "status": "canceled"}

    def advance(self, delivery: dict, to: str) -> dict:
        """사람(가게·운영자) 또는 데모 자동 진행이 테스트 배달 단계를 넘긴다."""
        self._maybe_fail("advance")
        if to not in self.MOVES.get(delivery["status"], ()):
            raise AdapterError("rejected", "지금 배달 상태에서는 그렇게 바꿀 수 없어요")
        return {"status": to}


ADAPTERS: dict[str, DeliveryAdapter] = {"test": TestDeliveryAdapter()}


def get(adapter_id: str) -> DeliveryAdapter:
    return ADAPTERS[adapter_id]


def test_adapter() -> TestDeliveryAdapter:
    return ADAPTERS["test"]          # type: ignore[return-value]
