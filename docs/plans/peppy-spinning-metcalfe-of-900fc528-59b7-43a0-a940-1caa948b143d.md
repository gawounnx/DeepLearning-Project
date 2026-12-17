# 학습률 후보·결합 방식 목록 반영 (결정 안건 A 일부 + B)

## Context
- 차가원 님이 결정 안건 문서의 추천안을 채택했다. 시간에 민감하지 않은 것만 지금 정한다.
  - **B 결합 방식 목록:** `mnli_frozen_small` = [B0, F1, F2], `sst2_frozen_full` = [B0, F1, F2]
  - **A 학습률 후보:** 백본 고정 `lr_candidates` = [1e-4, 1e-3, 1e-2], 파인튜닝 `finetune_lr_candidates` = [2e-5, 5e-5, 8e-5]
- 에폭·조기 종료·배치와 파인튜닝 전용 에폭은 **metis GPU 시간 측정 후** 정하므로 이번에는 TBD로 남긴다. 그래서 본 실험 전개는 여전히 `epochs`/`early_stopping`/`batch_size` TBD로 거부된다(의도된 동작).
- 근거:
  - H2(소량에서 효과가 더 큼)는 H1 대표 방식 F2와 B0가 필요하다. F1을 넣으면 섞기 효과(F1−B0)도 함께 볼 수 있다.
  - H4(탐색적)는 F2 층 가중치를 MNLI와 비교하고, B0·F1은 오차율 기준선 역할을 한다.
  - 백본 고정 학습률은 768차원 선형·작은 헤드라 로그 간격 3개로 잡았다.
  - 파인튜닝 학습률은 논문 Table 6(MNLI 5e-5, SST-2 8e-5) 주변이다.

## 변경
1. **`configs/week1_env.yaml`** `training_budget`: `lr_candidates`, `finetune_lr_candidates`를 채운다. 주석에 "11/25 결정 안건 A, 에폭·배치는 GPU 측정 후"를 적는다.
2. **`configs/experiment_matrix.yaml`**: `mnli_frozen_small`과 `sst2_frozen_full`의 `fusion_methods`를 채우고, TBD 주석을 결정 기록으로 바꾼다.
3. **`docs/SPEC.md`** §결정 필요 사항
   - 313행("학습률 후보 3개의 값, 에폭 수, …"): 학습률 두 가지는 결정 제안(근거 포함)으로 적고, 에폭·조기 종료·배치는 "GPU 측정 후 결정"으로 남긴다.
   - 317행(소량·SST-2 결합 방식 목록): 결정 제안(근거 포함)으로 바꾼다. 형식은 다른 항목처럼 "고용민 PR 리뷰 후 확정"이다.
4. **테스트 `tests/test_matrix.py`** (실제 설정 상태를 보는 2개)
   - `test_real_config_files_are_refused_while_values_are_tbd`: "fusion_methods is TBD"를 기대하던 줄을 바꾼다. 이제 소량·SST-2 목록은 채워져서 메시지에 없어야 하고, `training_budget.epochs` TBD와 `BEST_FUSION` 거부는 그대로다.
   - `test_real_budget_is_read_as_tbd`: 남은 TBD가 `["epochs", "early_stopping_patience", "batch_size"]`인지 본다.
   - 새 테스트: 실제 설정의 결합 방식 목록과 학습률 후보가 결정값과 같은지 확인한다. 소량 목록에 H2에 필요한 B0·F2가 들어 있는지도 본다.
5. **`docs/03-plan.md`**: §8 기록과 마지막 verify만 고친다. 상태 칸은 바꾸지 않는다. 이 값은 특정 Task 하나가 아니라 T-08d~h 공통 선행 조건이다.

공유 파일이라 고용민 님 리뷰가 필요하다. `Gawoun`에는 PR #29가 열려 있으므로 **새 브랜치 `Gawoun-budget`**(`main`에서 시작)을 쓴다. 커밋은 `feat(T-08d): ...`로 쓴다(본 실험 첫 Task의 선행 조건). PR #29와는 SPEC·03-plan의 다른 줄을 고치지만, §8 끝에서 겹칠 수 있다.

## 검증
- 새·수정 테스트 RED → GREEN. `python scripts/verify.py` exit 0.
- 셸 확인: `run_queue.py --dry-run`(main, 실제 설정)이 남은 TBD로 `training_budget.epochs`·`early_stopping`·`batch_size`만 알려 주는지 본다. 소량·SST-2 결합 방식과 학습률 후보는 더 이상 나오지 않아야 한다.
- 답변에 metis 시간 측정 명령(백본 고정 실행 1개 + 파인튜닝 실행 1개)을 정리해 드린다.
