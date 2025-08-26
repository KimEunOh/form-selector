"""
연차 신청서 전용 처리기

연차 신청서의 특별한 처리 로직을 담당합니다.
"""

import logging
import json
from typing import Dict, Any, Optional
from datetime import datetime, timedelta
import re
from urllib.parse import urlparse

import requests

from .base_processor import BaseFormProcessor
from ..core.config import get_settings
from ..utils import (
    parse_duration_to_days,
    parse_relative_date_to_iso,
)  # 새로운 유틸리티 함수 임포트


class AnnualLeaveProcessor(BaseFormProcessor):
    """연차 신청서 전용 처리기"""

    def __init__(self, form_config: Optional[Dict[str, Any]] = None):
        super().__init__(form_config)
        logging.info("AnnualLeaveProcessor initialized")

    def preprocess_slots(self, slots: Dict[str, Any]) -> Dict[str, Any]:
        """연차 신청서 전처리

        연차 신청서는 특별한 전처리가 필요하지 않습니다.
        """
        logging.debug("AnnualLeaveProcessor: No special preprocessing needed")
        return slots

    def convert_items(self, slots: Dict[str, Any]) -> Dict[str, Any]:
        """연차 신청서 아이템 변환

        연차 신청서는 아이템 리스트가 없으므로 변환하지 않습니다.
        """
        logging.debug("AnnualLeaveProcessor: No items to convert")
        return slots

    def postprocess_slots(self, slots: Dict[str, Any]) -> Dict[str, Any]:
        """연차 신청서 후처리
        - end_date 또는 duration에 기간이 명시된 경우, 이를 leave_days로 변환합니다.
        - 시작일과 leave_days를 기반으로 종료일을 계산합니다.
        """
        # 1. 기간 정보가 다른 슬롯에 잘못 들어갔는지 확인하고 leave_days로 이동
        duration_source_slots = ["end_date", "duration", "leave_days"]
        parsed_days = None

        if not slots.get("leave_days"):  # leave_days가 비어있을 때만 시도
            for slot_name in duration_source_slots:
                source_value = slots.get(slot_name)
                if isinstance(source_value, str):
                    days = parse_duration_to_days(source_value)
                    if days is not None:
                        parsed_days = days
                        slots["leave_days"] = parsed_days
                        logging.info(
                            f"Moved duration from '{slot_name}' ({source_value}) to 'leave_days' ({parsed_days} days)."
                        )
                        # 기간을 찾았으면, 원래 슬롯은 비워주어 혼동을 방지
                        if slot_name == "end_date":
                            slots["end_date"] = None
                        break  # 첫 번째로 찾은 기간 정보를 사용

        # 2. 시작일과 기간(leave_days)으로 종료일 계산
        start_date_str = slots.get("start_date")
        leave_days = slots.get("leave_days")
        end_date_str = slots.get("end_date")

        # 종료일이 없거나, 유효한 날짜 형식이 아닐 때만 계산 시도
        is_end_date_invalid = not end_date_str or not re.match(
            r"\d{4}-\d{2}-\d{2}", str(end_date_str)
        )

        if start_date_str and leave_days and is_end_date_invalid:
            try:
                # leave_days가 "3"과 같이 문자열일 수 있으므로 float으로 변환
                days_to_add = float(leave_days)
                # '3일간'은 시작일 포함 3일이므로 (3 - 1)일을 더해야 함
                # 반차(0.5) 등 1일 미만은 날짜를 더하지 않음
                delta = days_to_add - 1 if days_to_add >= 1 else 0

                start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
                end_date = start_date + timedelta(days=int(delta))
                slots["end_date"] = end_date.isoformat()
                logging.info(
                    f"Calculated end_date: {slots['end_date']} from start_date: {start_date_str} and leave_days: {leave_days}"
                )
            except (ValueError, TypeError) as e:
                logging.warning(
                    f"Could not calculate end_date from start_date='{start_date_str}' and leave_days='{leave_days}'. Error: {e}"
                )

        # 3. 시작일과 종료일이 있는데 연차일수가 없으면 역으로 계산
        start_date_str = slots.get("start_date")
        end_date_str = slots.get("end_date")
        leave_days = slots.get("leave_days")

        if (
            start_date_str
            and end_date_str
            and not leave_days
            and re.match(r"\d{4}-\d{2}-\d{2}", str(start_date_str))
            and re.match(r"\d{4}-\d{2}-\d{2}", str(end_date_str))
        ):
            try:
                start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
                end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()

                if end_date >= start_date:
                    calculated_days = (end_date - start_date).days + 1
                    slots["leave_days"] = float(calculated_days)
                    logging.info(
                        f"Calculated leave_days: {slots['leave_days']} from start_date: {start_date_str} and end_date: {end_date_str}"
                    )
            except (ValueError, TypeError) as e:
                logging.warning(
                    f"Could not calculate leave_days from start_date='{start_date_str}' and end_date='{end_date_str}'. Error: {e}"
                )

        if "reason" not in slots or not slots["reason"]:
            slots["reason"] = "개인 사유"

        return slots

    def _get_approval_api_base(self) -> Optional[str]:
        """환경설정(APPROVAL_API_BASE_URL)을 기반으로 전자결재 API 베이스를 반환합니다."""
        try:
            settings = get_settings()
            base = (
                settings.APPROVAL_API_BASE_URL
                if settings and getattr(settings, "APPROVAL_API_BASE_URL", None)
                else None
            )
            if not base:
                return None
            return str(base).rstrip("/")
        except Exception as e:
            logging.warning(f"Failed to derive approval api base: {e}")
            return None

    def fetch_remainder_count(self, drafter_id: str) -> Optional[float]:
        """전자결재 API(APPROVAL_API_BASE_URL)/remainder 에서 잔여 연차를 조회합니다."""
        base_url = self._get_approval_api_base()
        if not base_url:
            logging.info("Approval API base URL not available; skip remainder fetch")
            return None

        url = f"{base_url}/remainder"
        try:
            logging.info(
                "AnnualLeaveProcessor: Fetch remainderCnt url=%s drafterId=%s",
                url,
                drafter_id,
            )
        except Exception:
            pass
        try:
            # 외부 폼 렌더러(app/api/external_form.py)와 동일하게 평면 JSON 바디 사용
            # 서버가 params/query 또는 nested JSON을 요구하지 않도록 단일 경로로 통일
            resp = requests.post(
                url,
                json={"drafterId": str(drafter_id)},
                timeout=5,
            )
            # 디버그 print 제거
            if not resp.ok:
                logging.warning(
                    f"Remainder API non-200 response: {resp.status_code} {resp.text[:200]}"
                )
                return None

            data = resp.json()
            if isinstance(data, dict):
                # 응답 예시 호환: { code, message, data: { totalCnt, remainderCnt } }
                inner = data.get("data") if isinstance(data.get("data"), dict) else None
                rc = None
                if inner and ("remainderCnt" in inner):
                    rc = inner.get("remainderCnt")
                elif "remainderCnt" in data:
                    rc = data.get("remainderCnt")
                try:
                    logging.info(
                        "[processor] remainder raw resp=%s extracted remainderCnt=%s",
                        json.dumps(data, ensure_ascii=False)[:500],
                        rc,
                    )
                except Exception:
                    pass
                # 디버그 print 제거
                if rc is not None:
                    return rc
            logging.warning("Remainder API response did not include 'remainderCnt'")
        except Exception as e:
            logging.warning(f"Failed to fetch remainder count: {e}")
        return None

    def convert_to_api_payload(self, form_data: Dict[str, Any]) -> Dict[str, Any]:
        """연차 신청서 폼 데이터를 API Payload로 변환 (Legacy 형식과 동일)"""
        logging.info("AnnualLeaveProcessor: Converting form data to API payload")

        # 기존 Legacy API 형식과 동일한 구조 사용
        drafter_id = (
            form_data.get("drafterId") or form_data.get("drafter_id") or "00009"
        )
        # 잔여 연차를 외부 API에서 조회하여 apdInfo에 포함 (apdInfo는 dayList 계산 이후 최종 세팅)
        remainder_cnt = self.fetch_remainder_count(drafter_id=drafter_id)
        mst_pid = (
            str(self.form_config.get("mstPid"))
            if isinstance(self.form_config, dict)
            and self.form_config.get("mstPid") is not None
            else "1"
        )
        payload = {
            "mstPid": mst_pid,
            "aprvNm": "연차 신청서",
            "drafterId": drafter_id,
            "docCn": form_data.get("reason", "개인 사유"),
            "lineList": [],
            "dayList": [],
            "amountList": [],
        }

        # dayList 구성 (연차 날짜 정보) - 날짜 범위 전체 생성
        start_date = form_data.get("start_date", "")
        end_date = form_data.get("end_date", "")
        leave_type = form_data.get("leave_type")
        dv_type_from_form = form_data.get("dvType")

        # 휴가 종류를 API dvType으로 변환
        dv_type_map = {
            "annual": "DAY",
            "half_day_morning": "HALF_AM",
            "half_day_afternoon": "HALF_PM",
            "quarter_day_morning": "QUARTER_AM",
            "quarter_day_afternoon": "QUARTER_PM",
        }
        dv_type = dv_type_from_form or dv_type_map.get(leave_type or "annual", "DAY")

        if start_date and end_date:
            try:
                # 날짜 문자열을 datetime 객체로 변환
                start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
                end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()

                logging.info(
                    f"[연차 신청서] dayList 생성 시작: {start_date} ~ {end_date}"
                )

                if start_dt <= end_dt:
                    current_date = start_dt
                    while current_date <= end_dt:
                        payload["dayList"].append(
                            {
                                "reqYmd": current_date.isoformat(),  # YYYY-MM-DD 형식
                                "dvType": dv_type,
                            }
                        )
                        current_date += timedelta(days=1)

                    logging.info(
                        f"[연차 신청서] dayList 생성 완료: {len(payload['dayList'])}개 날짜"
                    )
                else:
                    logging.warning(
                        f"[연차 신청서] 잘못된 날짜 순서: start_date({start_date}) > end_date({end_date})"
                    )

            except ValueError as e:
                logging.error(
                    f"[연차 신청서] 날짜 파싱 오류: {e}, start_date={start_date}, end_date={end_date}"
                )
            except Exception as e:
                logging.error(f"[연차 신청서] dayList 생성 중 예외 발생: {e}")
        elif start_date:
            # end_date가 없고 start_date만 있는 경우 (당일 휴가)
            payload["dayList"].append({"reqYmd": start_date, "dvType": dv_type})
            logging.info(f"[연차 신청서] 당일 휴가 dayList 생성: {start_date}")
        else:
            logging.warning(
                f"[연차 신청서] 시작일이 누락되어 dayList를 생성할 수 없습니다."
            )

        # apdInfo 최종 구성: totalDay는 입력 값 우선, 없으면 dayList 기반 산출
        total_day_value = form_data.get("totalDay") or form_data.get("leave_days")
        if total_day_value in (None, ""):
            try:
                dv_to_day = {
                    "DAY": 1.0,
                    "HALF_AM": 0.5,
                    "HALF_PM": 0.5,
                    "QUARTER_AM": 0.25,
                    "QUARTER_PM": 0.25,
                }
                computed = 0.0
                for d in payload.get("dayList", []):
                    dv = (d.get("dvType") or "DAY").upper()
                    computed += dv_to_day.get(dv, 1.0)
                total_day_value = computed if computed else ""
            except Exception as e:
                logging.warning(f"[연차 신청서] totalDay 계산 실패: {e}")
                total_day_value = total_day_value or ""

        apd_info_meta = {
            "totalDay": total_day_value if total_day_value is not None else "",
            "remainderCnt": remainder_cnt if remainder_cnt is not None else "",
        }
        payload["apdInfo"] = json.dumps(apd_info_meta, ensure_ascii=False)

        # 결재라인 정보 추가 (Legacy와 동일하게 aprvPslId 사용)
        if "approvers" in form_data and form_data["approvers"]:
            for approver in form_data["approvers"]:
                payload["lineList"].append(
                    {
                        "aprvPsId": approver.aprvPsId,  # Legacy 형식: aprvPslId
                        "aprvDvTy": approver.aprvDvTy,
                        "ordr": int(approver.ordr),
                    }
                )

        logging.info("AnnualLeaveProcessor: API payload conversion completed")
        return payload
