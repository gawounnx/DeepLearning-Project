# T-06b 계획: 결과 레코드 JSON 저장/로드 · 실험 행렬 전개 · `run_experiment.py` CLI

## Context
T-06a(PR #15)로 실행 seam `run_experiment(config, provider) -> ResultRecord`가 생겼지만, 레코드는 메모리에만 있다.
T-06b는 (1) 레코드를 파일로 남기고 다시 읽어 판정 seam(PR #17 `judge_hypotheses`)에 넣을 수 있게 하고,
(2) `configs/experiment_matrix.yaml`을 `RunConfig` 목록으로 펼치며(T-06c 대기열 입력), (3) CLI 한 줄로 실행 → 레코드 파일을 만든다.
완료 기준(03-plan): "CLI 한 줄로 실행 → 레코드 파일 생성, 다시 읽어 판정 seam에 넣을 수 있음", 검증: "CLI 디버깅 실행 + 왕복 직렬화 테스트".

공유/고위험 파일(`contracts.py`, `configs/`, SPEC, `judgment.py`)은 **바꾸지 않는다.** 새 모듈 2개 + CLI 1개 + 테스트.

## 1. `src/layer_fusion/records.py` (새 파일) — 직렬화
- `run_config_to_dict` / `run_config_from_dict`: enum → 값 문자열, `lr_candidates` tuple↔list, `expected_cache_meta`는 기존 `providers.cache_metadata_to_dict` / `cache_metadata_from_dict` 재사용.
- `result_record_to_dict` / `result_record_from_dict`: `PredictionRecord`(`length_bucket` enum 포함) 복원.
  - `lr_tuning_scores: dict[float, float]`는 JSON 키가 문자열이 되므로 `[[lr, score], ...]` 쌍 목록으로 저장. 발산 후보의 `inf` 점수는 문자열 `"inf"`로 명시 인코딩.
  - 그 밖의 비유한 값은 `json.dumps(allow_nan=False)`로 **저장 시 오류**(표준 JSON만 씀).
  - 최상위에 `"record_format": 1` — 형식이 바뀌면 로드가 거부.
  - 알 수 없는 키·빠진 키는 `ValueError`(엄격 파싱, `cache_metadata_from_dict`와 같은 방침).
- `save_result_record(record, output_dir, *, overwrite=False) -> Path`: `<output_dir>/<run_id>.json`. 임시 파일에 쓰고 `os.replace`로 원자적 교체(중간에 죽어도 반쪽 파일 없음). **이미 있으면 `FileExistsError`**(AGENTS §7 결과 덮어쓰기 금지). `overwrite=True`는 `run_kind=debug` 레코드에만 허용.
- `load_result_record(path)`, `load_result_records(runs_dir) -> list[ResultRecord]`(`*.json` 정렬 순).
- `find_lr_selection_record(record, records)`: 재사용 실행(`fixed_lr` 있음) 레코드에 대해, 같은 설정 조합(데이터셋·데이터 양·결합 방식·층 부분집합·백본 조건·입력 설정, + run_kind·track)이고 `config.seed == lr_selection_seed`, `fixed_lr is None`인 선택 실행 레코드를 찾는다(SPEC §결정 필요 사항: "T-06b·T-07·T-09는 선택 실행 레코드를 찾아 참조"). 없거나 여러 개면 `LookupError`/`ValueError`.

## 2. `src/layer_fusion/matrix.py` (새 파일) — 행렬 전개
- `load_training_budget(env_path) -> TrainingBudget(lr_candidates, epochs, early_stopping_patience, batch_size)`: `week1_env.yaml` `training_budget` 읽기, `null`은 `None` 유지(현재 모두 null). `early_stopping`은 정수 patience로 해석.
- `expand_experiment_matrix(matrix_path, env_path, *, experiment_ids=None, seeds=None, run_kind=MAIN, budget_overrides=None) -> list[RunConfig]`
  - 실험마다 `input_setting(s)` × `layer_subset(s)` × `fusion_methods` × `seeds` 곱으로 펼침. 순서: 실험 → 입력 설정 → 층 부분집합 → 결합 방식 → 시드 오름차순(첫 시드 = 학습률 선택 실행).
  - **TBD는 추측하지 않고 거부**(AGENTS §2): `seeds: null`, `fusion_methods: null`, `BEST_FUSION`, 예산 `null` → 어떤 실험의 어떤 키가 TBD인지 모아서 `ValueError`.
    - `seeds`·`budget_overrides`는 **`run_kind=debug`일 때만** 허용(본 실험 값은 11/30 고정 문서에서만 옴).
  - `expected_cache_meta`는 `cache_build.load_env_config(env).cache_metadata(input_setting, resolve_cache_dtype(env, None))`로 **자동 생성**(§8 11/18 합의 "본 실험 expected_cache_meta 필수(T-06b에서 자동 생성)").
  - 모든 config는 `fixed_lr=None`. 첫 시드 결과로 나머지 시드에 `fixed_lr`/`lr_selection_seed`를 채우는 건 대기열(T-06c) 몫 — 도우미 `with_selected_lr(config, selection_record) -> RunConfig`만 제공(`dataclasses.replace`).
  - `reproduction_track` 블록은 무시(T-06e).

## 3. `scripts/run_experiment.py` (스텁 교체)
- 기존 인자 유지 + `--env-config`, `--lr-candidates`, `--epochs`, `--early-stopping-patience`, `--batch-size`, `--fixed-lr`, `--lr-selection-seed`, `--device`, `--overwrite`.
- `--cache-dir` 기본값을 `data/cache/<cache_name(dataset, input_setting)>`로(`cache_build.cache_name` 재사용). 디버그 캐시는 `--cache-dir data/cache_debug/mnli_limit200`처럼 직접 지정.
- 예산: `week1_env.yaml` 값을 쓰고, CLI 덮어쓰기는 **debug만**. main이면 `expected_cache_meta` 자동 생성, debug면 생략(기존 `check_provider_for_run`이 허용).
- 흐름: 인자 → `RunConfig` → `CacheProvider(cache_dir)` → `run_experiment` → `save_result_record` → 저장 경로 출력. 본 실험 동시 실행 잠금은 T-06c.
- 로직은 테스트 가능하게 `build_run_config(args)` / `main(argv)`로 분리.

## 4. 테스트 (`tests/test_records.py`, `tests/test_matrix.py`, `tests/test_run_experiment_cli.py`)
- 왕복: `FakeLayerVectorProvider` + `run_experiment`로 만든 **실제 레코드**(MNLI matched/mismatched, F2 층 가중치, 발산 `inf` 점수 포함 케이스) → 저장 → 로드 → `==` 동일, enum이 enum으로 복원(`is RunKind.DEBUG` 성립).
- 로드한 레코드를 `judgment.select_main_records`에 넣어 debug가 빠지는지(PR #17 병합 전이면 이 한 개는 `RunKind` 비교로 대신 확인).
- 덮어쓰기 거부, debug `overwrite` 허용, main `overwrite` 거부, 손상/형식 불일치 파일 거부, NaN 저장 거부.
- `find_lr_selection_record`: 찾기 / 없음 / 다른 설정 조합과 섞이지 않음.
- 행렬: 실제 `configs/experiment_matrix.yaml`로 TBD 거부 메시지 확인, 임시 YAML로 곱 개수·순서·`expected_cache_meta`, debug만 seeds/예산 덮어쓰기.
- CLI: `save_layer_cache`로 tmp 디렉터리에 작은 캐시 작성 → `main([...])` 한 번 → JSON 1개 생성 → 로드 성공. main + TBD 예산이면 학습 전에 거부.

## 수정/생성 파일
- 새: `src/layer_fusion/records.py`, `src/layer_fusion/matrix.py`, 테스트 3개
- 수정: `scripts/run_experiment.py`, `docs/03-plan.md`(T-06b 상태·§8 로그만), `runner.py`의 `make_run_id` docstring 한 줄(타임스탬프 안 붙인다는 결정)
- 안 건드림: `contracts.py`, `configs/`, SPEC, GLOSSARY, `judgment.py`

## 검증
1. `pytest tests/test_records.py tests/test_matrix.py tests/test_run_experiment_cli.py`
2. 로컬 CLI 디버그 실행: tmp 합성 캐시로 `python scripts/run_experiment.py --dataset mnli --fusion F2 --seed 0 --run-kind debug --cache-dir <tmp> --lr-candidates 1e-3 --epochs 1 --early-stopping-patience 1 --batch-size 32 --output-dir <tmp>/runs --device cpu` → JSON 생성, 파이썬에서 다시 로드 확인.
3. `python scripts/verify.py` 전체 통과.
4. (선택) metis에서 `data/cache_debug/mnli_limit200`로 같은 CLI 디버그 실행 — GPU 작업은 차가원이 직접.
