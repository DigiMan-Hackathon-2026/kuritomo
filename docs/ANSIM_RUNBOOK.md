# 찍으면 안심 실기기 테스트

작성일 2026-11-28 · 상태 시연용

LINE 1:1 채팅에서 클리닉 광고와 한국 약 포장 정보를 확인한다. 공식 LINE 웹훅은 클리닉과 약 사진을 처리한다. 전용 테스트 채널을 쓰면 시연 채널을 건드리지 않고 리허설할 수 있다.

## 실행

1. 팀 [kusuri](https://github.com/DigiMan-Hackathon-2026/kusuri)를 실행한다. FastAPI를 LINE 앱에서만 접근 가능한 주소에 띄운다.
2. LINE 앱에 `ANSIM_KUSURI_URL=http://127.0.0.1:8100`, `ANSIM_CLINIC_CATALOG=data/ansim/clinics.demo.json`을 설정한다.
3. 전용 LINE 채널에서 테스트하거나, `ANSIM_SIMULATOR=photos`로 실행하고 로컬의 `/dev/line-agent`에 사진을 보낸다. 기본 시뮬레이터는 KAT 통화 리허설을 제공한다.
4. Mac에서는 Apple Vision을 먼저 쓰도록 아래 명령으로 빌드하고 `ANSIM_MAC_OCR_BIN`에 실행 파일의 절대 경로를 설정한다. Tesseract를 쓰는 환경에서는 최초 실행 시 한국어·일본어 언어 데이터를 내려받으므로 시연 전에 샘플을 한 장 보내 준비한다.

```sh
clang -fmodules -framework Foundation -framework Vision scripts/ansim/vision-ocr.m -o /tmp/ansim-vision-ocr
```

## 확인 시나리오

- 클리닉명과 주소를 읽을 수 있는 테스트 이미지 또는 `클리닉 데이뷰의원 서울 강남구 강남대로 494`를 보낸다. 심평원 자료 링크와 접수처 질문이 온다. 이름만 보내면 지점 확인을 위해 주소를 요청한다.
- 같은 채팅에 개인정보가 없는 한국 약 포장 테스트 사진 또는 `약 타이레놀정500mg`를 보낸다. 품목기준코드로 제품 정보를 읽고, 일본어·한국어 성분과 약사에게 보여줄 질문을 보낸다.
- 함량을 가린 사진에서는 제품을 특정하지 않고, 추가 사진을 요청한다. 성분 분량은 기준 단위를 알고 있을 때만 표시한다.
- Kusuri에 일본어 번역이나 허가문서가 없으면 한국어 원문 또는 식약처 링크를 제공한다.
- 사진과 OCR 전문은 로컬 메모리에서 처리하고, Kusuri에 추출한 한국 약 이름만 보낸다. 확인용 이미지는 합성 샘플 또는 개인정보를 가린 샘플을 쓴다.

## 현재 데이터

클리닉 시연 카탈로그는 심평원에 공개된 1개 기관의 이름과 주소를 담고 있다. 카탈로그를 교체할 때 기관별 공식 URL과 확인한 날짜를 기록하고, 외국인환자 유치 등록은 같은 지점의 공식 출처를 별도로 확인한 경우에만 채운다. 팀의 매칭 모델 파일과 검수된 일본 약 데이터가 준비되면 각각 클리닉 후보 탐색과 성분 비교에 연결한다.

## Mac에서 모니터링

앱과 모니터에 같은 `ANSIM_MONITOR_PORT`와 32자 이상의 무작위 `ANSIM_MONITOR_TOKEN`을 설정한다. 설정 파일은 로컬에 둔다. 모니터에 앱의 로컬 주소(`ANSIM_MONITOR_APP_URL`), Funnel 공개 주소(`ANSIM_MONITOR_FUNNEL_URL`), `ANSIM_KUSURI_URL`을 설정한다. 로컬·공개 웹훅은 `LINE_CHANNEL_SECRET`으로 서명한 빈 이벤트를, `LINE_CHANNEL_ACCESS_TOKEN`이 있으면 공식 LINE 웹훅 테스트를 사용한다.

```sh
node --env-file=.env.local scripts/ansim/monitor.mjs
```

브라우저에서 `http://127.0.0.1:13124/`를 연다. LINE 요청 로그에는 무작위 요청 ID, 처리 단계, 분류된 결과, 소요 시간만 남는다. 모니터는 최근 1시간의 최대 1,000개 단계 이벤트를 메모리에 표시한다. 2회 연속 점검 실패는 화면과 모니터 콘솔에서 알린다. Mac이 꺼진 동안의 외부 감시는 별도로 실행해야 한다.
