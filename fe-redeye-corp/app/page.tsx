import { Badge } from "@/components/ui/badge";

export default function Home() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <svg
        aria-hidden="true"
        viewBox="0 0 88 52"
        className="mb-6 w-20 text-primary"
        fill="currentColor"
      >
        <path d="M0 26Q44-26 88 26Q44 78 0 26Z" />
        <circle cx="44" cy="26" r="18" fill="white" />
        <circle cx="44" cy="26" r="12" />
        <circle cx="49" cy="21" r="4" fill="white" />
      </svg>
      <h1 className="text-5xl font-bold tracking-[-0.065em] sm:text-7xl">
        RedEye Corp
      </h1>
      <p className="mt-4 text-base leading-7 break-keep text-zinc-600 sm:text-lg">
        프론트엔드 개발 환경이 준비되었습니다.
      </p>
      <Badge
        variant="outline"
        className="mt-7 gap-2 border-rose-200 bg-rose-50 px-3.5 py-1.5 text-primary"
      >
        <span aria-hidden="true" className="size-1.5 rounded-full bg-primary" />
        UI 렌더링 정상
      </Badge>
    </main>
  );
}
