"""Run locally: python scripts/create_admin.py. Never pass passwords as CLI arguments."""
from getpass import getpass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from auth_store import AuthStore, AuthError


if __name__ == '__main__':
    try:
        email = input('관리자 이메일: ')
        password = getpass('관리자 비밀번호 (12~128자): ')
        if password != getpass('비밀번호 확인: '):
            raise AuthError('비밀번호가 일치하지 않습니다.')
        AuthStore().bootstrap_admin(email, password)
        print('관리자 계정을 만들었습니다. 기존 환자 소유자는 변경하지 않았습니다.')
    except (AuthError, EOFError) as exc:
        print(str(exc))
        raise SystemExit(1)
