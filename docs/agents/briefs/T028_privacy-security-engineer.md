# T028 — 개인정보 기능과 보안 점검 (담당: privacy-security-engineer)
계약 **17절** 구현(동의 기록·철회, 접근 기록 본인 열람, 메모리·개인정보 삭제 요청과 처리 기한 10일, 가족 연결 해제·결제 권한 해제, 내 데이터 내려받기 형식). D27: 공유 범위 설정 없음.
그다음 `docs/07_privacy_requirements.md` PR-01~37 중 이미 구현된 부분(인증·세션·초대·로그)을 **공격자 관점 테스트**로 검증: 다른 가족 주문·건강정보 조회(404), 아동 세션의 결제·승인 API(403), 초대 번호 무작위 대입(429),
세션 만료, 비밀번호 해시, 로그에 비밀번호·카드·건강정보가 남는지, CSRF. 발견한 문제는 담당 파일을 고치지 말고 `docs/09_security_test_results.md`에 재현 방법과 함께 적는다.
처리방침·이용약관·환불 정책 초안(`web/shared/legal/*.html`, "법률 전문가 검토 필요" 표시).
쓸 수 있는 파일: `backend/app/routers/privacy.py`, `backend/app/services/privacy.py`, `backend/app/db/migrations/070_*.sql`, `tests/api/test_privacy*.py`, `tests/api/test_security*.py`, `docs/09_security_test_results.md`, `web/shared/legal/`. 포트 8647.
