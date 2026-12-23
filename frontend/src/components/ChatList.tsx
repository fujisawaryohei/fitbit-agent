"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { fetchChats } from "@/lib/api";
import type { Chat } from "@/types/chat";

// マウント時に一度だけ履歴を取得する。取り直したいときは親が key を変えて作り直す。
export default function ChatList() {
  const [chats, setChats] = useState<Chat[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // state の更新は Promise のコールバック内だけで行う（effect 内で同期的に setState しない）。
  // アンマウント後に返ってきた結果は ignore で捨てる。
  useEffect(() => {
    let ignore = false;
    fetchChats()
      .then((data) => {
        if (!ignore) setChats(data);
      })
      .catch((e) => {
        if (!ignore) setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, []);

  return (
    <div className="flex-1 overflow-y-auto px-2 py-2">
      {loading && <p className="px-2 py-2 text-sm text-gray-400">読み込み中...</p>}
      {error && <p className="px-2 py-2 text-sm text-red-600">{error}</p>}
      {!loading && !error && chats.length === 0 && (
        <p className="px-2 py-2 text-sm text-gray-400">チャットがありません</p>
      )}
      {!loading && !error && chats.length > 0 && (
        <ul className="flex flex-col gap-1">
          {chats.map((chat) => (
            <li key={chat.id}>
              <Link
                href={`/chat/${chat.id}`}
                className="block truncate rounded-md px-2 py-2 text-sm text-gray-700 hover:bg-gray-100"
                title={chat.title}
              >
                {chat.title}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
