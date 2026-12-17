# T-06e 재현 트랙 실행기 계획

## Context
- **T-06e** (03-plan, 담당 차가원, 마감 11/26). 근거: US 45, 46, ADR 0004.
  - 하는 일: 논문 설정 그대로 MNLI·SST-2 전체 데이터를 파인튜닝하고 3회 실행한다. 레코드는 `track=reproduction`으로 남긴다.
  - 완료 조건: "결과가 재현 트랙으로 표시되고 판정 입력에서 빠짐"
  - 확인 방법: 짧은 디버깅 실행 + 판정 제외 테스트
  - 다음 Task: T-08c(11/30, 본 실험 시작 전에 완료)
- **현재 코드 상태**
  - `runner.run_reproduction_track`는 `NotImplementedError` 스텁이다.
  - `experiment_matrix.yaml`의 `reproduction_track`에는 공개 점수만 있고, 하이퍼파라미터가 없다.
  - `judgment.select_main_records`, `make_run_id`(`repro-` 접두), 대기열의 재현 트랙 거부는 이미 있다.
- **논문 값** (arXiv 2412.13663v2, PDF 원문에서 확인)
  - Table 6, ModernBERT-base: MNLI LR 5e-5 / WD 5e-6 / 1 에폭, SST-2 LR 8e-5 / WD 1e-5 / 2 에폭
  - Table 5: GLUE dev 기준 MNLI 89.1, SST-2 96.0
  - 분류 헤드(transformers 5.23.0 ModernBERT 기본값): 평균 풀링 → Dense → GELU → LayerNorm → Linear
- **논문에 없는 값:** 배치 크기, warmup, 스케줄러, optimizer, 시드 값. → TBD로 둔다.
- **사용자 결정**
  1. 결합 방식 칸에 새 값 `PAPER_HEAD`를 추가한다(계약 변경).
  2. 에폭은 Table 6 값으로 고정하고 **마지막 모델**을 평가한다. 에폭마다 dev 오차율은 학습 곡선에 기록만 하고, 모델 선택에는 쓰지 않는다.
- 브랜치는 로컬 `Gawoun`(T-06b·c·d 위)이다. push는 앞 PR들이 병합된 뒤에 한다.

## 구현

### 1. 계약 (공통 파일, SPEC → contracts → tests 순)
- **`docs/SPEC.md`**
  - §데이터 형태 실행 설정에 두 가지를 적는다.
    - 결합 방식 값 `paper_head`(재현 트랙 전용)
    - 재현 설정: 가중치 감쇠, warmup 비율, 스케줄러
  - §결정 필요 사항
    - 재현 트랙 논문 값과 출처(Table 6)
    - 에폭 처리(고정 에폭, 마지막 모델) — 결정 제안
    - 배치, warmup, 스케줄러, 시드는 TBD
    - optimizer 구현 기본값 제안: AdamW, bias와 LayerNorm은 감쇠 제외(HF 관례). 논문에 없는 값이라 승인 대기로 둔다.
- **`src/layer_fusion/contracts.py`**
  - `FusionMethod.PAPER_HEAD = "paper_head"`
  - `@dataclass(frozen) ReproductionSettings(weight_decay: float, warmup_ratio: float, lr_scheduler: str)`
  - `RunConfig.reproduction: ReproductionSettings | None = None`
- **`tests/test_contracts.py`**: `SPEC_FIELDS`를 갱신한다.
- **`records.py`**: `reproduction`을 직렬화하고 다시 복원한다. 이 필드가 없는 예전 레코드(format 1)도 `None`으로 읽히게 한다.
- **`fusion.build_fusion_head(PAPER_HEAD)`**: `ValueError`를 낸다. 이 파일은 고용민 님 담당이라 한 줄만 바꾸고, PR #18과 겹치지 않게 처리한다.
- **`runner.run_experiment`**: 이미 재현 트랙을 거부한다. 여기에 `PAPER_HEAD`도 거부하게 한다.

### 2. `configs/experiment_matrix.yaml` (공통 파일)
- `reproduction_track` 각 항목에 다음을 넣는다.
  - 논문 값: `lr`, `weight_decay`, `epochs` (주석에 출처 Table 6)
  - TBD로 둘 값: `batch_size: null`, `warmup_ratio: null`, `lr_scheduler: null`, `seeds: null` (`num_runs: 3`은 그대로)

### 3. 새 모듈 `src/layer_fusion/reproduction.py`
- **`expand_reproduction(matrix_path, env_path, *, ids, seeds, run_kind, overrides)`**: `RunConfig` 목록을 만든다.
  - 값: `track=REPRODUCTION`, `fusion=PAPER_HEAD`, `backbone=FINETUNE`, `data_amount=FULL`, `lr_candidates=(lr,)`, `epochs`, `batch_size`, `reproduction=ReproductionSettings(...)`, `expected_cache_meta`(env, float32)
  - TBD 값은 모아서 거부한다. 덮어쓰기는 debug만 허용한다(`matrix` 패턴을 재사용).
- **`PaperHeadModel(nn.Module)`**: `AutoModelForSequenceClassification`을 감싼다.
  - `forward((ids, attention, _))`가 `logits`를 돌려준다.
  - 그래서 `TokenRowView`와 `training.evaluate`를 그대로 쓸 수 있다.
- **`run_reproduction(config, provider, *, device, model_factory)`**: 재현 실행 하나.
  - 데이터: `BackboneProvider`의 토큰화된 분할을 쓴다. 이 경로에서는 백본 모델을 불러오지 않는 옵션을 추가한다.
  - 튜닝 분할을 떼지 않는다. 논문 설정대로 **학습셋 전체**로 학습한다.
  - 학습 루프는 작게 따로 둔다(`train_head`는 튜닝 분할 기준 최적 에폭으로 되돌리므로 맞지 않음).
    - AdamW(논문 WD, bias와 LayerNorm은 감쇠 제외)
    - `transformers.get_scheduler(lr_scheduler, warmup)`
    - 고정 에폭을 다 돌고 마지막 모델을 쓴다.
    - 에폭마다 `learning_curve`에 train_loss와 dev 오차율을 남긴다.
  - 발산하면 `TrainingDivergedError`를 낸다.
  - `train_seconds`는 학습 단계만 잰다(본 실험과 같은 규칙).
  - 레코드 조립: 예측, MNLI matched/mismatched, 버전 정보는 `runner`의 코드를 헬퍼로 뽑아 함께 쓴다(`_predictions`, `_mnli_genre_error_rates`).
  - `trainable_params`는 전체 모델 기준으로 센다.
- `runner.run_reproduction_track` 스텁은 지운다. §1-2 표의 이름은 사람이 고쳐야 한다고 §8에 적는다.

### 4. CLI `scripts/run_reproduction.py`
- 인자: `--datasets mnli sst2`, `--output-dir results/repro`(본 실험과 다른 폴더), `--device`, `--dry-run`
- debug 전용 인자: `--debug`, `--seeds`, `--batch-size`, `--warmup-ratio`, `--lr-scheduler`, `--limit`
- **main 실행은 T-06c의 `main_queue_lock`을 잡는다.** 재현 트랙도 공용 GPU를 오래 쓰는 실행이기 때문이다(ADR 0009). debug는 잠금을 잡지 않는다.
- 이미 있는 레코드는 설정이 같을 때만 건너뛴다. `run_queue._matching_record`를 공개 함수로 바꿔 재사용한다.
- 첫 실패에서 멈춘다(T-06c와 같은 규칙).

### 5. 테스트 (CPU, 가짜 HF 분류 모델과 가짜 토크나이저)
- `tests/test_reproduction.py`
  - **완료 조건:** 레코드가 `track=reproduction`, `fusion=paper_head`, `run_id`가 `repro-`로 시작하고, `select_main_records`에서 빠진다.
  - 저장했다가 다시 읽으면 원본과 같다(`reproduction` 설정 포함).
  - MNLI 레코드에 matched/mismatched 오차율이 있다.
  - 고정 에폭: `learning_curve` 길이가 에폭 수와 같고, 보고된 오차율이 마지막 에폭 값과 같다. dev가 더 좋은 에폭이 있어도 마지막 모델을 쓴다.
  - 튜닝 분할을 떼지 않는다: 학습셋 전체로 학습했는지 학습 행 수로 확인한다.
  - 스케줄러: warmup 동안 학습률이 오르고 그 뒤 줄어든다(실제 optimizer 학습률 기록으로 확인).
  - 거부되는 경우: main 설정에 TBD가 있을 때, `PAPER_HEAD`를 본 실험이나 `build_fusion_head`에 쓸 때, 대기열에 넣을 때, `--limit` 표본으로 main을 돌릴 때
  - CLI: debug 실행은 별도 폴더에 레코드를 쓰고 잠금 파일을 만들지 않는다. main은 TBD로 거부되고 잠금 파일도 만들지 않는다.
- `test_records.py`: `reproduction` 필드가 없는 예전 레코드도 읽힌다.
- `test_contracts.py`: 새 필드와 새 값을 확인한다.
- 실제 모델 테스트 1개(가중치가 로컬에 있을 때만): 진짜 `ModernBertForSequenceClassification`으로 MNLI 소량을 CPU에서 1에폭 돌린다.

### 6. 문서
- `docs/03-plan.md`: T-06e 상태를 🔄로 바꾸고 §8에 기록한다.
- GLOSSARY는 "재현 트랙"이 이미 정의돼 있어 바꾸지 않는다. "논문 분류 헤드"라는 표현이 GLOSSARY와 맞는지만 확인한다.

## 검증
- `pytest tests/test_reproduction.py tests/test_contracts.py tests/test_records.py`를 돌리고, 끝나면 `python scripts/verify.py`를 돌린다.
- 결함 주입: 재현 트랙 표시 누락, 최적 에폭 선택, 튜닝 분할 사용, 감쇠 규칙 무시를 넣어 테스트가 잡는지 본다.
- 로컬 CPU: 실제 ModernBERT + MNLI `--limit 64` debug 실행으로 레코드 생성, 재로드, 판정 제외를 확인한다.
- **metis GPU 짧은 디버깅 실행(완료 조건)은 사용자가 실행한다.** 명령을 준비해 드린다. 예: `--debug --limit 2000 --seeds 0 --batch-size 32 --warmup-ratio 0.06 --lr-scheduler linear`. 이 값들은 디버깅용 임시값이고 결정값이 아니다.
- 커밋 `feat(T-06e): ...`은 로컬에만 둔다.

## 공통 파일과 팀 확인 (고용민 님 PR 리뷰)
- 공통 파일: `contracts.py`(PAPER_HEAD, ReproductionSettings), `configs/experiment_matrix.yaml`, `docs/SPEC.md`
- 결정 제안
  - 에폭 처리: 고정 에폭, 마지막 모델
  - optimizer: AdamW, 감쇠 제외 대상
- 남은 TBD (11/30 전에 팀이 정함): 배치 크기, warmup, 스케줄러, 시드 3개 값
