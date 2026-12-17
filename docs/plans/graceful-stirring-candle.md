# T-04b PR 2 계획: 캐시 생성 CLI, float16 실측, week1_env.yaml

## Context
T-04b(층 벡터 캐시, 마감 11/24, 임계 경로)는 PR 두 개로 나눴다. PR 1(#12: 추출기, writer, `CacheProvider`)은 재승인을 기다리고 있다. PR 2에서 할 일은 03-plan §8 기록(330, 331행)을 따른다.
1. `scripts/extract_cache.py` CLI 구현 (지금은 `NotImplementedError` 스켈레톤)
2. float16 범위 실측 → `configs/week1_env.yaml`의 `cache_dtype`, `include_special_tokens_in_pool` 기록
3. 시야 비율(`view_ratios`)과 토큰 길이를 캐시에 저장 (US 18: 보고 모듈의 길이 구간별 시야 비율 표에 필요)
4. PR 1 리뷰에서 넘긴 리팩토링 3건

PR 2가 끝나면 T-08b(실제 캐시 생성, GPU)를 바로 시작할 수 있다. `CacheMetadata` 데이터셋 필드는 고용민의 계약 PR이 먼저 필요하므로 **이번 범위에서 뺀다**. T-04b 완료 조건에 포함된 항목도 아니다. 후속 작업으로 기록한다.

## 브랜치 운영
`Gawoun`에 푸시하면 지금 열린 PR #12에 커밋이 섞인다. 그래서 **로컬에서 작업하고 커밋까지만 한다. 푸시와 PR 2 생성은 PR #12가 머지된 뒤에 한다.** 머지 후에는 `git merge origin/main`을 하고 푸시한 다음 새 PR을 연다.

## 변경 사항

### A. 디스크로 바로 쓰는 2단계 writer (`src/layer_fusion/extraction.py`)
MNLI 학습 캐시는 float16으로 약 14GB다. 현재 `save_layer_cache`는 메모리에 있는 배열을 `np.save`로 다시 쓰므로 디스크에 두 번 쓰게 된다. 그래서 writer를 둘로 나눈다.
- `begin_split(output_dir, split_name, n_docs, metadata) -> np.memmap`: 메타데이터 일치, 기존 split/`.partial` 거부 같은 검사는 지금 `save_layer_cache`와 같게 한다. `<split>.partial/`을 만들고 그 안에 `vectors.npy`를 `open_memmap`으로 열어 돌려준다.
- `finish_split(output_dir, split_name, result: ExtractionResult)`: 인덱스 파일(doc_ids, labels, token_lengths, genre_splits, **view_ratios**, `report.json`)과 `metadata.json`을 쓰고 이름을 바꿔 확정한다.
- `abort_split(output_dir, split_name)`: 이 호출이 만든 `.partial`만 지운다.
- `save_layer_cache`는 위 세 함수를 쓰는 얇은 래퍼로 남긴다. 기존 테스트와 시그니처는 유지한다.
- 리팩토링 "save_layer_cache가 묶음 타입을 받게"는 `finish_split(result)`로 해결한다.

### B. 리팩토링 나머지 2건
- `_max_length_cap` → `inputs.max_length_cap(input_setting, lfull_cap)`로 옮긴다. `TRUNCATION_BUDGETS`와 같은 파일에 있게 된다.
- `ExtractionResult.report`의 dict를 `ExtractionReport` 데이터클래스로 바꾼다. 필드는 num_docs, max_abs_value, float16_round_trip_max_error, max_input_length, truncated_doc_ratio, **elapsed_seconds**, device다. 추출 시간이 학습 시간에 들어가는지는 아직 TBD지만, 측정값은 남겨 둔다.

### C. 시야 비율 저장 (`providers.py`)
- `VIEW_RATIOS_FILE = "view_ratios.npy"`를 추가하고 `LayerVectorBatch.view_ratios: list[float] | None`을 둔다.
- `get_split`이 이 파일을 불러오고 길이를 검사한다. `contracts.py`가 아니라 providers 쪽 컨테이너라 공유 계약은 바뀌지 않는다.

### D. CLI `scripts/extract_cache.py`
기존 `check_runtime_lock.py`와 `measure_imdb_lengths.py`의 CLI 패턴(argparse, JSON 보고)을 따른다.
- **인자:** `--dataset`, `--input-setting`, `--env-config`, `--output-dir`, `--splits train eval`, `--device`, `--batch-size`, `--limit N`, `--dtype`(설정값을 덮어씀), `--report-only`
- **설정값 출처:** 모델 이름, transformers 버전, attn, compile, Lfull 상한, `include_special_tokens_in_pool`, `cache_dtype`을 `week1_env.yaml`에서 읽는다. 값이 `null`인데 `--dtype`도 없으면 **오류로 멈춘다**(결정되지 않은 값은 지어내지 않음).
- **데이터:** `data.load_dataset_splits`로 불러온다. `--limit`을 주면 split마다 고정 시드로 표본을 뽑고 원래 순서는 유지한다. 출력 기본값은 `data/cache_debug/`로 바꿔 본 실험 캐시와 섞이지 않게 한다. 이 폴더를 `.gitignore`에 추가한다.
- **흐름:** split마다 `begin_split` → `extract_layer_vectors(out=memmap)` → `finish_split`으로 진행한다. 예외가 나면 `abort_split`을 부른다.
- **`--report-only`:** 캐시를 저장하지 않고 float32로 추출한 보고만 JSON으로 남긴다. float16 실측에 쓴다.
- 코어 함수 `build_cache(records_by_split, env, ...)`를 따로 두어 테스트에서 레코드를 직접 주입할 수 있게 한다.

### E. float16 실측과 설정 기록
- **장소:** Mac CPU에서 표본으로 잰다. 데이터셋은 HF 로컬 캐시에 이미 있다(MNLI, SST-2, IMDB 확인). GPU 대기열은 쓰지 않는다.
- **표본 크기:**
  - MNLI: train 2,000, eval 1,000
  - SST-2: train·eval 각 1,000
  - IMDB: L128, L512, Lfull 각각 train·eval 300
- **결과 위치:** `docs/measurements/float16_range_check.json`(max_abs, 왕복 오차, 설정별 값).
- **표본의 한계와 대비:** 표본이므로 전체 데이터의 최댓값을 보장하지는 못한다. 대신 T-08b 본 생성에서는 배치마다 `check_float16_range`와 `check_finite`가 돌아서, 범위를 넘으면 그 캐시는 남지 않는다.
- **`week1_env.yaml` 값:** `cache_dtype: "float16"`은 실측 max_abs가 65,504보다 충분히 작을 때만 적고, 그렇지 않으면 `null`로 두고 보고한다. `include_special_tokens_in_pool: true`는 PR #8 합의를 따른다. 두 값 모두 근거 주석을 함께 단다. 공유 파일이므로 고용민 리뷰로 확정된다.

### F. 테스트 (CPU, 네트워크 없이)
- writer: begin, finish, abort 흐름. 실패 시 `.partial`이 남지 않는지, view_ratios 왕복, `report.json` 존재 (합성 배열 사용)
- CLI: env 로더에서 `cache_dtype: null`이고 `--dtype`도 없으면 오류
- CLI: `--limit` 표본이 결정적이고 순서를 유지하는지
- CLI: `build_cache`를 실제 ModernBERT로 소량 실행. 기존 `modernbert` fixture를 쓰고, 모델이 없으면 skip
- `inputs.max_length_cap` 단위 테스트

### G. 문서
- 03-plan §4 T-04b 상태를 `✅ 완료 (PR 병합 시)`로 바꾼다(§0 규칙). §8에 로그 1줄과 마지막 verify를 적는다. 데이터셋 필드는 후속 작업으로 명시한다.
- §6 표는 수정하지 않는다(사람만 수정 가능).

## 주요 파일
`src/layer_fusion/extraction.py`, `src/layer_fusion/inputs.py`, `src/layer_fusion/providers.py`, `scripts/extract_cache.py`, `configs/week1_env.yaml`(공유), `tests/test_extraction.py`, `tests/test_providers.py`, 새 파일 `tests/test_extract_cache_cli.py`, `docs/measurements/float16_range_check.json`, `docs/03-plan.md`, `.gitignore`

## 검증
1. 관련 pytest → `python scripts/verify.py`가 ALL PASSED인지 확인
2. CLI 실제 실행 확인: `python scripts/extract_cache.py --dataset sst2 --limit 50 --dtype float16 --output-dir data/cache_debug/sst2` → `CacheProvider`로 다시 불러 shape, 순서, view_ratios 확인
3. float16 실측 명령을 실행한 결과 JSON을 근거로 `week1_env.yaml`을 기록
4. `/code-review`와 `verification-before-completion` 절차

## 알릴 사람
고용민: `configs/week1_env.yaml`은 공유 파일이라 리뷰가 필요하다. 또 `LayerVectorBatch.view_ratios`가 추가되므로 T-09a 보고 모듈에서 쓸 수 있다는 점을 알린다.
