# T-04b 계획 — 층 벡터 추출기 · 캐시 writer · `CacheProvider`

## Context
- 다음 순서(Task ID 순): **T-04b** (차가원, 마감 11/24, 높음, Blocked by T-02a ✅·T-03b ✅). 임계 경로 T-02a → **T-04b** → T-08b(캐시 생성, 11/27).
- 03-plan 완료 조건: 패딩 제외 평균, 짧은 문서는 L512 = Lfull, 순서 일치. 확인: Seam ③ 남은 테스트 un-skip(현재 4개 — 하나는 T-03b에서 이미 품).
- SPEC: 모듈 4(추출기)·5(공급원), US 21–23·25·27, Seam ③, ADR 0005·0006.
- 팀 결정(PR #8 리뷰): `cache_dtype` = **float16 저장·로드 시 float32**(실측 최대 절댓값 확인 후 확정), `include_special_tokens_in_pool` = **true**.
- 리뷰에서 넘겨받은 항목: `TokenizedInputs` 데이터클래스, 문서별 시야 비율, 배치 토크나이징(MNLI 39만 건), 가짜 공급원이 모르는 split을 조용히 버리는 문제(PR #11 리뷰), `truncation_rule` 이름 형식 확인.
- 의존: 데이터 모듈(T-03a, **PR #11 리뷰 중**)은 CLI와 범위 측정에만 필요. 추출기 핵심은 PR #11과 독립.

## 변경 (커밋을 단계별로 나눔)

### 1. 입력 구성 정리 (`src/layer_fusion/inputs.py`) — T-03b 후속
- `build_tokenized_inputs` 반환을 `TokenizedInputs` 데이터클래스로(키 7개 dict → 필드). 기존 테스트는 속성 접근으로만 수정, 동작 동일.
- `view_ratios`(문서별 시야 비율, `compute_view_ratio(input_length)`) 필드 추가 — US 18.
- 토크나이저 호출을 **배치**로(텍스트 목록 한 번에, `add_special_tokens=False`). 결과는 기존과 같아야 함 → 기존 테스트가 회귀 검사.

### 2. 추출기 (`src/layer_fusion/extraction.py`)
- `extract_layer_vectors(records, model_name, transformers_version, attn_implementation, torch_compile, input_setting, lfull_max_length_cap, include_special_tokens_in_pool, batch_size, dtype, device="cpu") -> (vectors, metadata, report)`:
  - 실행 중 `transformers.__version__`이 인자와 다르면 오류(ADR 0005 버전 고정).
  - `build_tokenized_inputs` → **길이순 정렬해 배치**(패딩 낭비 감소) → 끝나면 **원래 문서 순서로 복원**(US 27).
  - 배치마다 `pad_token_id`로 패딩 + attention mask, `output_hidden_states=True`, 23개 층마다 `masked_token_mean`. `include_special_tokens_in_pool=False`면 `[CLS]`/`[SEP]` 위치도 mask에서 뺌(둘 다 지원, 기본은 설정값).
  - `torch.no_grad`, `model.eval()`, `torch_compile`이면 `torch.compile`.
  - `report`: 전체 **최대 절댓값**, float16 왕복 최대 오차, 문서 수, 길이 통계. `dtype="float16"`인데 최대 절댓값이 float16 범위를 넘으면 **오류**(저장 전에 멈춤).
  - 반환 메타: `CacheMetadata`(모델·버전·attn·compile·input_setting·cap·`truncation_rule_name`·특수 토큰 포함·dtype).
- `save_layer_cache(output_dir, split_name, vectors, doc_ids, labels, metadata, token_lengths=None, genre_splits=None) -> Path`:
  - 형식: `output_dir/metadata.json`(CacheMetadata, enum은 값) + `output_dir/<split>/vectors.npy`(dtype 그대로) + `doc_ids.json` + `labels.npy` + 선택 `token_lengths.npy`·`genre_splits.json`.
  - 같은 폴더에 다른 메타로 쓰려 하면 오류(덮어쓰기 금지 — AGENTS §7 캐시 보호), 같은 메타면 split 추가 허용. 모양 `[N,23,768]`·길이 일치 검사.

### 3. `CacheProvider` (`src/layer_fusion/providers.py`, 공통 파일)
- `CacheProvider(cache_dir)`: `metadata.json` 로드 → `CacheMetadata`. `get_split`은 `vectors.npy`를 **`mmap_mode="r"`**로 열어 `LayerVectorBatch` 반환(컨테이너 RAM 24GB 상한 대응, float16 그대로; 소비자가 미니배치 단위로 float32 변환 — docstring에 명시).
- `validate_for_run`은 T-04a의 `check_provider_for_run` 재사용(이미 연결됨).
- `make_synthetic(doc_records=...)`: `train`/`eval` 외 split이 있으면 **오류**(지금은 조용히 버림, PR #11 리뷰 항목).

### 4. 테스트 (TDD — 먼저 실패 확인)
- Seam ③ un-skip (실제 ModernBERT, 가중치 캐시 없으면 skip, CPU에서 짧은 문서 몇 개):
  - `test_cache_shape_and_doc_id_label_order`: 추출 → 저장 → `CacheProvider`로 읽기 → `[N,23,768]`, doc_id·라벨 순서 원본과 일치(길이순 정렬 후 복원 확인 위해 길이가 섞인 문서 사용).
  - `test_mean_pooling_excludes_padding_tokens`: 같은 문서를 혼자 / 긴 문서와 한 배치로 → 벡터 동일.
  - `test_short_docs_under_512_identical_between_l512_and_lfull`: L512와 Lfull 벡터 동일.
  - `test_cache_records_creation_metadata_and_rejects_mismatch`: 저장 메타 = 추출 메타, 다른 기대 메타면 `CacheConfigMismatchError`.
- CPU 단위 테스트(모델 불필요): 캐시 저장·읽기 왕복(가짜 벡터), mmap·dtype 유지, 다른 메타 덮어쓰기 거부, `make_synthetic` 모르는 split 오류, 버전 불일치 오류, float16 범위 초과 오류.

### 5. CLI · 범위 측정 · 설정 (PR #11 병합 후)
- `scripts/extract_cache.py`: `--dataset --split --input-setting --output-dir --device --batch-size --limit`. `week1_env.yaml`에서 버전·attn·compile·cap·dtype·특수 토큰 읽음, `data.load_dataset_splits`로 문서 로드, 추출·저장, report JSON 출력.
- **범위 측정**(Mac CPU): MNLI·SST-2·IMDB(L512·Lfull) 각 수백 건을 `--limit`로 추출 → 최대 절댓값·float16 왕복 오차 → `docs/measurements/cache_range_check.json`.
- 측정이 float16 범위 안이면 `configs/week1_env.yaml`: `cache_dtype: "float16"`, `include_special_tokens_in_pool: true`(근거 주석). 공통 파일 → 고용민 리뷰.
- PR #11이 늦으면 5번만 후속 PR로 분리.

### 6. `docs/03-plan.md` (같은 PR, §0 새 규칙)
- T-04b `✅ **완료** (PR #N 병합 시)`, T-04 묶음 제목 ✅, §8 기록(결정 값 기록, `truncation_rule` 형식은 팀 확인 요청).

## 범위 밖 / 보고
- `CacheMetadata`의 **데이터셋 필드**: 고용민이 SPEC→contracts부터 반영하기로 함. 그 변경이 먼저 들어오면 추출기·writer가 채우도록 맞추고, 아니면 후속 작업으로 남김.
- 실제 전체 캐시 생성은 T-08b(GPU). 이번엔 GPU에서 Seam ③만 한 번 돌려 확인(서버 `git pull` 후).

## 검증
- 새 테스트 실패 확인 → 구현 후 `pytest tests/test_extraction.py tests/test_providers.py tests/test_inputs_and_buckets.py -v`.
- `python scripts/verify.py` ALL PASSED, Seam ③ skip 0개(가중치 있는 Mac 기준).
- Mac에서 `scripts/extract_cache.py --limit 200`으로 실제 데이터 소량 추출 → 저장 → `CacheProvider` 로드 확인.
- GPU 서버 컨테이너: `git pull` 후 Seam ③ 테스트 실행(결과는 붙여 받아 PR에 기록).
- PR 전에 `/code-review`.
