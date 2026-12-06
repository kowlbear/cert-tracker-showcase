# 05_operate — INDEX

실배포가 있을 때만 갱신한다. 배포를 안 했으면 안 했다고 적는다.

- [01_runbooks/](01_runbooks/README.md)
- [02_delivery_status/](02_delivery_status/README.md)

현재(2026-12-01): 표준 구성 배포 없음. **과금되는 Azure 자원 없음** — 평가 전용 GPU VM의 리소스 그룹을 2026-12-01에 삭제했다(다시 만드는 법: [01_runbooks/azure_resetup.md](01_runbooks/azure_resetup.md)). 데모 프로필을 2026-11-30에 하루 배포하고 삭제했다(`portfolio/captures/azure-ops-2026-11-30.txt`). 평가 전용 GPU VM(`infra/eval-vm/`, `rg-certeval`)을 2026-11-30에 띄워 7b 평가·QA에 썼고, 2026-12-01 새벽에 **할당 해제**(컴퓨트 과금 중지, 디스크·공용 IP는 남음)했다. 14b 평가를 마친 뒤 2026-12-01에 리소스 그룹째 삭제했다. 표준 배포 권장안: [01_runbooks/standard_deploy_recommendation.md](01_runbooks/standard_deploy_recommendation.md).
