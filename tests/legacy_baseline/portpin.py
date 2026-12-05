#!/usr/bin/env python3
"""port=0 으로 여는 127.0.0.1 TCP 서버를 8601~8609 중 빈 포트로 바꿔 준다. 사용: python3 portpin.py <스크립트> [인자...]"""
import os, runpy, socket, socketserver, sys

PORTS = range(8601, 8610)
_orig_bind = socketserver.TCPServer.server_bind

def _bind(self):
    host, port = self.server_address[:2]
    if port == 0 and host in ("127.0.0.1", "localhost"):
        last = None
        for p in PORTS:
            try:
                self.server_address = (host, p)
                _orig_bind(self)
                sys.stderr.write("[portpin] bind %s:%d\n" % (host, p))
                return
            except OSError as e:            # 이미 쓰는 중이면 다음 포트
                last = e
                self.socket.close()
                self.socket = socket.socket(self.address_family, self.socket_type)
        raise OSError("8601~8609 포트가 모두 사용 중: %s" % last)
    return _orig_bind(self)

socketserver.TCPServer.server_bind = _bind

if __name__ == "__main__":
    script = os.path.abspath(sys.argv[1])
    sys.argv = [script] + sys.argv[2:]
    sys.path.insert(0, os.path.dirname(script))
    runpy.run_path(script, run_name="__main__")
