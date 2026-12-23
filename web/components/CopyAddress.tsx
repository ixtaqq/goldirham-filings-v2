"use client";

import { useState } from "react";
import { Icon } from "./Icon";

export function CopyAddress({ address }: { address: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(address);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      // The address is plain text beside the button, so it can still be selected.
    }
  }
  return (
    <div className="address">
      <code>{address}</code>
      <button type="button" className="quiet" onClick={copy}>
        <Icon name={copied ? "check" : "copy"} />
        <span role="status">{copied ? "Copied" : "Copy"}</span>
      </button>
    </div>
  );
}
