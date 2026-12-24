작성일시 2026-12-23 17:09 (KST)

최종 수정일시 2026-12-23 17:09 (KST)

# RedEye Corp 프론트엔드

[공용 Dev Container 진입 안내](../README.md) · [API·DB 실행 안내](../be-redeye-corp/README.md)

- Next.js App Router 시작 화면 `/` 한 개, 외부 API와 DB 연결 없이 단독 확인 가능
- Node.js 26.15.1, pnpm 11.25.0, Next.js 16.5.3, React·React DOM 19.3.1
- TypeScript 6.0.3, Tailwind CSS·`@tailwindcss/postcss` 4.3.5, PostCSS 8.5.35, Biome 2.6.11
- shadcn/ui의 `new-york` 스타일 `Badge` 소스 적용, 설정 확인에 사용한 shadcn CLI 4.24.1

## 최초 설치와 잠금 파일 확인

Dev Container의 Bash에서 실행, 새 의존성 볼륨 생성 후에도 동일 절차 적용

```bash
cd /workspace/redeye-corp/fe-redeye-corp/
node --version
pnpm --version
pnpm install --frozen-lockfile
pnpm peers check
```

- `package.json`과 `pnpm-lock.yaml` 일치 및 호환성 경고 부재 확인
- `node_modules`는 Linux 볼륨 사용, Windows 설치 결과와 분리

## 평소 실행과 화면 확인

```bash
cd /workspace/redeye-corp/fe-redeye-corp/
pnpm dev
```

1. 터미널의 개발 서버 주소와 VS Code **포트** 탭의 3000 전달 상태 확인
2. Windows 브라우저에서 [http://localhost:3000/](http://localhost:3000/) 접속
3. 중앙의 붉은 눈 모양, `RedEye Corp` 제목, 개발 환경 확인 문구, 붉은 점이 있는 `UI 렌더링 정상` 배지 확인
4. 브라우저와 개발 터미널의 오류 여부 확인 후 `Ctrl+C`로 종료

- 배지는 해당 화면의 정적 표시 요소, API·DB 상태 판정은 [BE 문서](../be-redeye-corp/README.md) 참조
- 다른 서비스가 포트를 점유한 경우 해당 서비스 유지 및 전달 포트 충돌 여부 확인

## 정적 검사와 빌드

FE 종료 후 같은 디렉터리에서 실행

```bash
pnpm exec tsc --noEmit
pnpm lint
pnpm build
```

- 타입·Biome 린트 오류 0건, 빌드 종료 코드 0 및 `/` 경로 생성 확인
- `app/layout.tsx`에서 `app/globals.css` 로딩, `postcss.config.mjs`에서 Tailwind CSS 연결
- `app/page.tsx`에서 `@/components/ui/badge` 사용, 경로 기준은 `tsconfig.json` 및 `components.json`
- `.next/`, `next-env.d.ts`, `*.tsbuildinfo`, pnpm 캐시 및 의존성 디렉터리는 Git 제외
