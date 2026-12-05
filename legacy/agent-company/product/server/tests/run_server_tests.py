"""밥마중 백엔드 테스트 진입점: python3 product/server/tests/run_server_tests.py
서버는 각 테스트 안에서 빈 포트에 스레드로 떴다가 테스트가 끝나면 꺼진다(터미널에 남지 않는다)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover(HERE, pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    total = result.testsRun
    bad = len(result.failures) + len(result.errors)
    print("결과: 통과 %d / 실패 %d / 건너뜀 %d / 전체 %d" % (total - bad - len(result.skipped), bad, len(result.skipped), total))
    print("판정: " + ("PASS" if result.wasSuccessful() else "FAIL"))
    sys.exit(0 if result.wasSuccessful() else 1)
