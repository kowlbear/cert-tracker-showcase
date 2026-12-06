# Policy: main push before DEV deploy

1. DEV 배포는 `main`에 머지된 커밋에서만 시작한다(로컬·브랜치에서 직접 배포 금지).
2. 순서: main merge → CI(build·proof) → DEV 배포(`deploy_dev`) → DEV 검증(`verify_dev`).
3. DEV 검증 실패 시 PROD 승인 요청을 만들지 않는다. 롤백 후 원인 이슈를 연다.
4. PROD는 승인자(환경 보호 규칙) 승인 후 배포하고, DEV와 **동일한** 검증을 다시 실행한다.
5. 배포·롤백·승인 기록은 `sdd/05_operate`의 Delivery State로 남긴다(= 감사 추적).
