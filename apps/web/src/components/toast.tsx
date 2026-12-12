"use client";

import { useEffect } from "react";
import { Icon } from "./icon";

export type ToastNotice = {
  message: string;
  detail?: string;
  tone?: "success" | "pending" | "error";
};

export function Toast({
  notice,
  onDismiss,
  corner = false,
}: {
  notice: ToastNotice;
  onDismiss: () => void;
  corner?: boolean;
}) {
  const tone = notice.tone ?? "success";
  useEffect(() => {
    const timer = setTimeout(onDismiss, 4500);
    return () => clearTimeout(timer);
  }, [notice, onDismiss]);

  return (
    <div
      className={`toast toast-${tone}${corner ? " toast-corner" : ""}`}
    >
      <span className="toast-icon">
        <Icon
          name={
            tone === "success" ? "check" : tone === "error" ? "info" : "clock"
          }
          size={18}
        />
      </span>
      <div className="toast-copy" role="status" aria-atomic="true">
        <p className="toast-message">{notice.message}</p>
        {notice.detail && <p className="toast-detail">{notice.detail}</p>}
      </div>
      <button
        className="toast-dismiss"
        type="button"
        aria-label="Đóng thông báo"
        onClick={onDismiss}
      >
        <Icon name="close" size={18} />
      </button>
    </div>
  );
}
