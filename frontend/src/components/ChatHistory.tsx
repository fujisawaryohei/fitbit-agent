"use client";

import { useState } from "react";
import ChatList from "@/components/ChatList";
import NewChatModal from "@/components/NewChatModal";

export default function ChatHistory() {
  const [modalOpen, setModalOpen] = useState(false);
  // 値を変えると ChatList を作り直し、履歴を取り直す
  const [listKey, setListKey] = useState(0);

  return (
    <div className="flex h-full w-full flex-col">
      <div className="flex items-center justify-between border-b border-gray-200 px-3 py-3">
        <span className="text-sm font-semibold text-gray-700">チャット履歴</span>
        <button
          type="button"
          onClick={() => setModalOpen(true)}
          aria-label="新しいチャット"
          className="flex h-7 w-7 items-center justify-center rounded-md text-gray-600 hover:bg-gray-100"
        >
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path
              d="M12 5v14M5 12h14"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
        </button>
      </div>

      <ChatList key={listKey} />

      <NewChatModal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        onChatCreated={() => setListKey((key) => key + 1)}
      />
    </div>
  );
}
