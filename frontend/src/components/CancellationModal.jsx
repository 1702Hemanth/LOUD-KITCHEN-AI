import { useState } from "react";

export default function CancellationModal({ target, onCancel, onConfirm }) {
  const [busy, setBusy] = useState(false);
  const itemCancellation = Boolean(target.itemId);
  const title = itemCancellation ? `Cancel ${target.itemName}?` : `Cancel ${target.orderName}?`;

  const handleSubmit = async event => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    try {
      await onConfirm(target);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <form className="confirm-card" role="dialog" aria-modal="true" aria-labelledby="cancellation-title" onSubmit={handleSubmit}>
        <div className="confirm-icon">!</div>
        <div className="section-label">{itemCancellation ? "INDIVIDUAL ITEM" : "ENTIRE ORDER"}</div>
        <h3 id="cancellation-title">{title}</h3>
        <p>
          {itemCancellation
            ? `Only ${target.itemName} will be cancelled from order #${target.orderId}.`
            : "All cancellable items in this order will be cancelled."} This action cannot be undone.
        </p>
        <div className="modal-actions">
          <button type="button" className="secondary-btn" onClick={onCancel} disabled={busy}>Keep it</button>
          <button type="submit" className="danger-btn" disabled={busy}>
            {busy ? "Cancelling…" : itemCancellation ? "Confirm item cancellation" : "Confirm order cancellation"}
          </button>
        </div>
      </form>
    </div>
  );
}
