"""Explicit loopback-only access for the temporary portable test edition."""
import os


def validate_local_mode(env=None):
    env = os.environ if env is None else env
    if env.get('AGRI_LOCAL_TEST_MODE') != '1':
        return False
    port = env.get('PORT', '8768')
    if (env.get('HOST') != '127.0.0.1'
            or env.get('PUBLIC_ORIGIN', '').rstrip('/') != 'http://127.0.0.1:' + port
            or env.get('STORAGE_BACKEND') != 'local'
            or not env.get('DATABASE_URL', '').startswith('sqlite:')
            or env.get('COOKIE_SECURE', '0') != '0'):
        raise RuntimeError('免登录测试仅允许本机127.0.0.1、SQLite与本地文件，不可用于云端或局域网部署。')
    return True


def valid_local_request(client_host, host_header, headers, port):
    return (client_host == '127.0.0.1'
            and host_header == '127.0.0.1:' + str(port)
            and not any(h in headers for h in ('forwarded', 'x-forwarded-for', 'x-forwarded-host', 'x-real-ip')))
