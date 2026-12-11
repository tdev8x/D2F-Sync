import http.client
import http.server
import json
import os
import re
import socket
import socketserver
from pathlib import Path

SOCKET = Path('/discovery/catalog.sock')
OPERATIONS = re.compile(r'/version|/v[0-9]+\.[0-9]+/(?:containers/json\?all=1|images/sha256:[0-9a-f]{64}/json)')


class Engine(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(8)
        self.sock.connect('/var/run/docker.sock')


class Discovery(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if not OPERATIONS.fullmatch(self.path):
            self.send_error(403)
            return
        engine = Engine('docker')
        try:
            engine.request('GET', self.path)
            response = engine.getresponse()
            if response.status != 200:
                self.send_error(503)
                return
            data = json.load(response)
            if self.path == '/version':
                result = {'ApiVersion': data['ApiVersion']}
            elif '/images/' in self.path:
                result = {'RepoDigests': data.get('RepoDigests', [])}
            else:
                result = []
                for obj in data:
                    item = {k:obj[k] for k in ('Id','Names','Image','ImageID','State','Mounts')}
                    labels = obj.get('Labels') or {}
                    item['Labels'] = {k:labels.get(k) for k in ('backup.internal','com.docker.compose.service')}
                    result.append(item)
            body = json.dumps(result).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            self.send_error(503)
        finally:
            engine.close()


if __name__ == '__main__':
    SOCKET.unlink(missing_ok=True)
    with socketserver.UnixStreamServer(str(SOCKET), Discovery) as server:
        os.chmod(SOCKET, 0o600)
        server.serve_forever()
