# T-08d 선행: 학습 예산 3개 값 채우기 (batch_size는 TBD 유지)

## Context
- T-08d 본 실험은 12/1에 시작하는데, `configs/week1_env.yaml` `training_budget`에 아직 `null`인 값이 4개 남아 있다. 결정 기록은 이슈 #32에 있다.
- 사용자가 추천안을 채택했다: `epochs` 20(상한), `early_stopping` 3(patience), `extract_time_included_in_train_time` false.
  - 상한은 시간을 아끼는 값이 아니라 안전장치로 넉넉히 잡는다. 측정상 F4·B0+는 10에폭까지 튜닝 오차가 계속 내려가서 상한이 낮으면 H1 비교가 B0 쪽으로 기운다.
  - 파인튜닝도 같은 값을 쓴다(`TrainingBudget` 공유). 조기 종료 덕분에 예상 시간은 약 10시간이고, 최악은 약 40시간이다.
- `batch_size`는 metis에서 파인튜닝 배치 64의 VRAM을 잰 뒤 정한다(사용자 실행). 이번 변경에서는 `null`로 둔다.
- 브랜치: Gawoun의 PR #31(승인됨, 아직 머지 안 됨)이 열려 있다. 그래서 **로컬 커밋까지만** 하고, #31이 머지된 뒤 올려서 새 PR을 연다(사용자 선택).

## 변경 (공유 파일: 고용민 리뷰 필요)
1. `configs/week1_env.yaml` `training_budget`
   - `epochs: 20`, `early_stopping: 3`, `extract_time_included_in_train_time: false`
   - `batch_size: null`은 그대로 두고, "metis 배치 64 VRAM 실측 후 결정(이슈 #32)" 주석을 단다.
   - 각 값에 근거 주석을 한 줄씩 단다.
2. `docs/SPEC.md` §결정 필요 사항
   - 313행: "에폭 수·조기 종료 기준 → 결정 제안(2026-11-26, 차가원 채택 — 고용민 PR 리뷰 후 확정)"으로 적는다. 함께 적을 내용은 상한 20의 근거, patience 3, 파인튜닝 전용 에폭은 두지 않음(공유, 예상·최악 시간), 배치는 미정이다.
   - 318행: `extract_time_included_in_train_time` = false(추출 시간은 캐시 `report.json`에 따로 보고, 캐시를 모든 결합 방식이 공유하기 때문)로 결정 제안을 적는다.
   - 값을 지어내지 않는다. 배치는 TBD로 남긴다.
3. `tests/test_matrix.py`
   - `test_real_budget_is_read_as_tbd`: `missing() == ["batch_size"]`로 바꾸고 이름·주석도 고친다.
   - `test_real_config_files_are_refused_while_values_are_tbd`: `"training_budget.batch_size is TBD"`를 확인하고, epochs는 TBD 아님을 확인한다.
   - 새 값을 고정하는 확인(`epochs == 20`, `early_stopping_patience == 3`)을 `test_real_config_holds_the_agenda_a_and_b_values`에 추가하거나, 같은 모양의 테스트를 하나 더 만든다.
4. `docs/03-plan.md`: §8에 로그 한 줄만 추가한다. T-08d 상태 칸은 `⬜ 대기` 그대로 둔다(배치 미정, 본 실험 전).

## 안전 확인 (메모리: TBD 테스트 사고)
- 값을 채우기 전에 `match="TBD"`로 거부를 확인하는 테스트를 모두 찾는다. 실제 설정 파일에 기대서 TBD 거부를 확인하는 테스트가 있으면 `tbd_env`(`tests/conftest.py`) 복사본으로 바꾼다.
  - 지금 확인된 것: CLI 테스트는 `tbd_env`를 쓴다. `test_matrix.py`의 두 개는 확장만 하므로 학습을 시작하지 않는다.
- `batch_size`가 아직 `null`이라 실제 설정으로는 계속 거부된다. 그래도 `timeout 500`을 걸어 실행한다.

## 검증
- `timeout 500 python -m pytest tests/test_matrix.py tests/test_run_experiment_cli.py tests/test_run_queue.py -q`
- `timeout 600 python scripts/verify.py` → ALL PASSED
- 셸 확인: `python -c "from layer_fusion.matrix import load_training_budget; print(load_training_budget('configs/week1_env.yaml'))"`로 epochs=20, patience=3, batch=None인지 본다.
- `expand_experiment_matrix`가 `batch_size is TBD`만 보고하는지(BEST_FUSION 제외) 확인한다.

## 이후 (이번 범위 밖)
- 사용자가 metis 배치 64 측정 결과를 알려 주면 `batch_size`를 채운다. 이슈 #32 확인 항목도 갱신한다.
- #31이 머지되면 Gawoun에 main을 합치고(force push 금지) 올린 뒤, PR "feat(T-08d): 학습 예산 epochs·early_stopping·extract_time 확정 제안"을 연다. 리뷰어는 고용민이다.
