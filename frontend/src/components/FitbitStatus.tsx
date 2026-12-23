"use client";

import { useSyncExternalStore } from "react";

function isFitbitConnected(): boolean {
  return /(?:^|;\s*)fitbit_connected=true/.test(document.cookie);
}

// Cookie には変更イベントが無いため購読はしない（マウント時の値を読むだけ）
function subscribe(): () => void {
  return () => {};
}

// サーバーでは document.cookie を読めないので null（未確定）を返し、ハイドレーション後に確定させる
function getServerSnapshot(): boolean | null {
  return null;
}

export default function FitbitStatus() {
  const connected = useSyncExternalStore<boolean | null>(
    subscribe,
    isFitbitConnected,
    getServerSnapshot
  );

  if (connected === null) return null;

  return (
    <div className="flex items-center gap-3">
      {connected ? (
        <span className="flex items-center gap-1.5 text-sm text-white/90 font-medium">
          <span className="w-2 h-2 rounded-full bg-white inline-block" />
          接続済み
        </span>
      ) : (
        // /auth/fitbit はページではなく、バックエンドへ rewrite される OAuth 開始 URL なので <Link> ではなく全画面遷移させる
        // oxlint-disable-next-line nextjs/no-html-link-for-pages
        <a
          href="/auth/fitbit"
          className="text-sm px-3 py-1.5 rounded-md bg-white text-[#00B0B9] font-medium hover:bg-gray-100 transition-colors"
        >
          Fitbit と連携する
        </a>
      )}
    </div>
  );
}