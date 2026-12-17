# T-06a 리뷰 반영 계획 — PR #15 고용민 변경 요청

## Context
- PR #15(T-06a 실행 seam)에 고용민 님이 2026-11-19 **변경 요청**을 남겼다. 결정 제안 1–5에 대한 의견과 병합 전 필수 수정 5건이다. 필수 수정은 로컬에서 재현해 확인했다(`lr=inf`가 통과함, `patience=0`이 통과함, main과 재현 트랙의 `run_id`가 같음).
- 사용자는 아래 결정 권장안 2·3/4·5로 진행하기로 승인했다.
- 결과: 같은 PR #15(`Gawoun` 브랜치)에 수정 커밋을 올리고, 리뷰에 항목별 답글을 단다.

## 결정 반영 (SPEC §결정 필요 사항 문구 수정, 공유 파일)
1. **설정 조합 키에 백본 조건 추가.** 재사용 실행(`fixed_lr`)은 `lr_tuning_scores={}`·`lr_search_seconds=None`이다. 후속 작업(T-06b/T-07/T-09)은 같은 설정 조합에서 `lr_selection_seed`를 시드로 가진 선택 실행 레코드를 찾아 참조한다는 문장을 추가한다.
2. **조기 종료의 개선 판정은 (튜닝 오차율, 튜닝 손실) 순서 비교로 한다.** 오차율이 낮아지거나, 같으면서 손실이 낮아지면 개선이다. 학습률 동률 규칙과 같다. SPEC US 3 문구도 "학습률을 고르고 조기 종료 시점을 정하는 데에만"으로 GLOSSARY와 맞춘다.
3·4. **튜닝 분할은 계속 공유하고, 시간을 분리한다.** `train_seconds`는 학습 단계(순전파·역전파·optimizer)만 잰다. 에폭마다 하는 튜닝 평가 시간은 새 필드 `tuning_eval_seconds`에 넣는다(보고하는 모델 기준). `lr_search_seconds`는 모든 후보의 학습과 튜닝 평가 시간을 합한 값이다.
5. **AdamW 가중치 감쇠는 2차원 이상 가중치 행렬에만 0.01을 건다.** bias와 F2 `layer_logits`에는 0을 쓴다. 이 규칙을 모든 결합 방식에 똑같이 적용하므로, F2가 F1(균일 가중치) 쪽으로 당겨지는 편향이 사라진다.
- **발산 처리(필수 수정 1에 대한 정책):** 에폭의 학습 손실이나 튜닝 손실이 유한하지 않으면 그 후보는 **발산**으로 보고 선택에서 뺀다. `lr_tuning_scores`에는 `inf`로 기록한다(JSON 직렬화는 T-06b에서 처리). 후보가 모두 발산하거나 `fixed_lr`가 발산하면 `TrainingDivergedError`를 낸다. SPEC에 한 줄로 기록한다.

## 변경 파일
### `src/layer_fusion/contracts.py` + `tests/test_contracts.py` + SPEC §데이터 형태
- `ResultRecord.tuning_eval_seconds: float | None = None`을 추가하고 `SPEC_FIELDS`에도 넣는다. 결과 레코드 설명에 "튜닝 평가 시간"을 추가한다.

### `src/layer_fusion/training.py`
- `train_head` 입력 검사: `epochs`·`patience`·`batch_size`가 1 미만이면 `ValueError`, `lr`이 유한한 양수가 아니면 `ValueError`. 기존 `assert`는 없앤다.
- RNG: `fork_rng(devices=...)`에 CUDA를 쓸 수 있으면 모든 CUDA 디바이스(`range(torch.cuda.device_count())`)를 넣는다. `manual_seed`가 모든 디바이스의 시드를 바꾸기 때문이다.
- `make_optimizer(head, lr)`(공개 함수): 파라미터를 `ndim >= 2`인 것(감쇠 0.01)과 나머지(0)로 나눠 AdamW에 넘긴다. 상수는 `WEIGHT_DECAY = 0.01`.
- 시간 측정: 에폭마다 학습 단계와 튜닝 평가를 `_sync` 후 따로 잰다. `TrainOutcome`의 필드를 `train_seconds`·`tuning_eval_seconds`로 나누고 `diverged: bool`을 추가한다.
- 발산: 에폭이 끝날 때 `train_loss`나 `tuning_loss`가 `math.isfinite`가 아니면 `diverged=True`로 표시하고 멈춘다. 이때는 `best_state`를 갱신하지 않는다. GPU 동기화는 에폭마다 한 번만 하고 배치마다 하지 않는다.
- 개선 판정: `(error, loss) < (best_error, best_loss)`.
- `TrainingDivergedError(RuntimeError)`를 정의한다.

### `src/layer_fusion/runner.py`
- `check_training_budget`: 학습률은 `math.isfinite`로 검사하고, `patience`는 1 미만이면 거부한다.
- `_check_run_inputs(config, eval_batch)` 신설:
  - `track == REPRODUCTION`이면 거부한다(`run_reproduction_track` 몫).
  - IMDB면 `input_setting`과 eval `token_lengths`가 꼭 있어야 하고, IMDB가 아니면 `input_setting`이 None이어야 한다.
  - MNLI의 `genre_splits` 값은 {"matched","mismatched"} 안에 있어야 한다.
- `make_run_id`: 재현 트랙이면 앞에 `repro-`를 붙인다(main 트랙은 형식을 그대로 둔다).
- 학습률 선택: 위치 튜플 `fits`를 `_Candidate(lr, head, outcome)` dataclass로 바꾼다. 발산한 후보는 빼고 `min`으로 고르며, 모두 발산하면 `TrainingDivergedError`를 낸다. `fixed_lr`로 학습했는데 발산해도 같은 오류를 낸다.
- 평가셋 손실이 유한하지 않으면(입력에 NaN) `ValueError`를 낸다.
- `ResultRecord`에 `train_seconds=outcome.train_seconds`, `tuning_eval_seconds=outcome.tuning_eval_seconds`를 넣는다.

### 테스트
- `tests/test_runner.py`:
  - 잘못된 설정 parametrize에 `lr=inf`, `lr=nan`, `patience=0`, 재현 트랙, IMDB인데 `input_setting`이 없는 경우, SST-2인데 `input_setting`이 있는 경우를 추가한다.
  - 알 수 없는 장르가 섞인 MNLI 공급원은 오류인지 확인한다.
  - 재현 트랙 `run_id`가 main과 다른지 확인한다.
  - NaN 입력 벡터면 `TrainingDivergedError`가 나는지 확인한다.
  - 발산하는 후보 하나는 빠지고 나머지 중에서 선택되는지 확인한다(`lr=1e6` 같은 큰 후보 사용, 안 되면 monkeypatch).
  - `make_optimizer`의 그룹 구성을 확인한다: F2 `layer_logits`와 bias는 0, classifier weight는 0.01.
  - `train_head(epochs=0)`이면 `ValueError`인지 확인한다.
  - 시간 필드 관계를 확인한다: `train_seconds > 0`, `tuning_eval_seconds > 0`, `lr_search_seconds >= train_seconds + tuning_eval_seconds`.
  - CUDA가 있을 때만 도는 테스트로 전역 CUDA RNG가 그대로인지 확인한다.
  - 조기 종료 테스트의 기대값을 (오차율, 손실) 순서 비교에 맞게 고친다.
- `tests/test_execution_seam.py`: 텔레메트리 테스트에서 `tuning_eval_seconds`도 확인한다.
- `tests/conftest.py`: `23, 768` 대신 `layers.NUM_LAYER_VECTORS`·`HIDDEN_SIZE`를 쓴다. 리뷰의 선택 항목이다. monkeypatch 테스트는 그대로 두고 답글에서 이유를 설명한다.

### `docs/03-plan.md`
- L305 `**마지막 verify**`를 실제 실행 결과로 갱신하고, §8에 리뷰 반영 로그 한 줄을 남긴다. 상태 열은 바꾸지 않는다.

## 반영 후
- 커밋 2개를 만든다: `docs(T-06a): ...`(SPEC·GLOSSARY·contracts 결정 반영), `fix(T-06a): ...`(코드·테스트). 둘 다 `Gawoun`에 push한다.
- PR #15에 리뷰 답글을 단다. 결정 1–5를 어떻게 처리했는지, 필수 수정 1–5를 어느 커밋에서 고쳤는지, 선택 항목을 어떻게 처리했는지 적는다. 그 뒤 재리뷰를 요청한다.

## Verification
- `pytest tests/test_runner.py tests/test_execution_seam.py tests/test_contracts.py -q`
- `python scripts/verify.py`가 ALL PASSED여야 한다. skip 수는 10이어야 한다(CUDA 테스트가 skip되면 11).
- 리뷰에서 지적한 사례를 직접 다시 돌려 이제 막히는지 확인한다: `lr=inf`, `patience=0`, 재현 트랙 `run_id`.
