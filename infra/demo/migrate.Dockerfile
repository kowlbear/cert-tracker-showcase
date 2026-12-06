# 데모 프로필 마이그레이션 이미지: api/Dockerfile 의 migrate 타깃(alembic·psql) 위에 db/·seed/ 를 얹는다.
# 로컬 compose 는 저장소를 /kit 으로 마운트하지만 Container Apps Job 은 마운트가 없다.
# deploy.sh 가 db/·seed/ 만 담은 임시 컨텍스트로 빌드한다(저장소 전체가 컨텍스트로 올라가지 않게).
ARG BASE
FROM ${BASE}
COPY --chown=appuser:appuser db /kit/db
COPY --chown=appuser:appuser seed /kit/seed
