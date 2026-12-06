# ADR-012: Ollama VM은 2단계 송신 정책(부트스트랩 때만 NAT 허용, 이후 완전 차단)

- 상태(Status): proposed (초안, B1 — 사람 결정 대기)
- 관련: roadmap 1b("외부 송신 차단, 다이제스트 고정 내려받기"), ADR-002(자체 호스팅 모델만)

## 맥락 (Context)

VM은 외부 송신이 차단돼야 하지만, NVIDIA 드라이버 확장·Ollama 설치·모델 pull은 인터넷이 필요하다. 또한 NSG는 서브넷 단위라 "ai-gateway만" 11434를 허용할 수 없고 Container Apps 서브넷 전체가 허용 대상이 된다.

## 결정 (Decision)

1. 템플릿 파라미터 `bootstrapEgress`(기본 true)가 true일 때만 VM 서브넷에 NAT 게이트웨이(+공용 IP, VM NIC에는 공용 IP 없음)와 80·443 송신 허용 규칙을 만든다. 모델 pull과 ID(다이제스트) 대조가 끝나면 false로 다시 배포해 NAT를 제거하고 인터넷 송신을 거부한다(서브넷 `defaultOutboundAccess: false`).
2. 모델 고정은 `ollama pull` 후 `ollama list`의 ID를 파라미터의 기대값과 대조하고, 다르면 부트스트랩을 실패시킨다.
3. 11434 인바운드는 Container Apps 서브넷 CIDR만 허용한다. 같은 서브넷의 api 앱도 네트워크상 닿을 수 있으나 api는 게이트웨이 별칭만 쓰고 Ollama 주소를 모른다(절대 규칙 1). 완전 분리는 별도 Container Apps 환경이 필요하다.

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| 송신 상시 허용(443만) | "외부 송신 차단" 요구 위반 | 없음 |
| 모델·드라이버를 Blob에 올려 사설로 배포 | 파일 준비·검증 절차가 크고 다이제스트 검증이 오히려 복잡 | 오프라인 환경 요구 |
| 게이트웨이용 전용 Container Apps 환경·서브넷 | 환경 2개(비용·운영 증가), 파일럿 규모에 과함 | api가 Ollama에 닿는 것을 네트워크로 막아야 할 때 |
| Azure Firewall로 FQDN 허용 목록 | 월 고정비가 큼(가격 계산기 확인 필요) | 상시 업데이트 경로가 필요할 때 |
| 모델 이미지 사전 구성(Compute Gallery) | 이미지 빌드 파이프라인 추가 | 재배포가 잦아질 때 |

## 결과 (Consequences)

- 좋아지는 것: 운영 상태에서 VM의 인터넷 경로가 없다. 모델 버전이 고정·검증된다.
- 감수하는 것: 프로비저닝이 2회(true → false). 부트스트랩 후 Ollama 업그레이드는 다시 true로 열어야 한다.
- 후속 작업: 최초 부트스트랩의 `NvidiaGpuDriverLinux` 확장과 Ollama 설치 스크립트 실제 동작은 사람이 첫 배포에서 확인(미검증).
