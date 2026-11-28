import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import CancellationModal from "./CancellationModal";
import { requestCancellation } from "../cancellation";

describe("cancellation confirmation", () => {
  it("submits whole-order cancellation without a reason field", async () => {
    const target = { orderId: 104, orderName: "Order #104" };
    const onConfirm = vi.fn().mockResolvedValue(true);
    render(<CancellationModal target={target} onCancel={vi.fn()} onConfirm={onConfirm} />);

    expect(screen.getByRole("heading", { name: "Cancel Order #104?" })).toBeTruthy();
    expect(screen.queryByLabelText(/reason/i)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Confirm order cancellation" }));

    await waitFor(() => expect(onConfirm).toHaveBeenCalledWith(target));
  });

  it("sends the correct item-cancellation request and requires a confirmed response", async () => {
    const api = vi.fn().mockResolvedValue({
      items: [{ id: 8, status: "CANCELLED" }]
    });
    const target = { orderId: 104, itemId: 8, itemName: "Masala Dosa" };
    const result = await requestCancellation(api, target);

    expect(api).toHaveBeenCalledWith("/orders/104/items/8/cancel", {
      method: "POST",
      body: "{}"
    });
    expect(result.items[0].status).toBe("CANCELLED");
  });

  it("sends a whole-order cancellation request and rejects an unconfirmed response", async () => {
    const api = vi.fn().mockResolvedValue({
      items: [{ id: 8, status: "PENDING" }]
    });

    await expect(requestCancellation(api, { orderId: 104 })).rejects.toThrow(
      "The server did not confirm that the order was cancelled."
    );
    expect(api).toHaveBeenCalledWith("/orders/104/cancel", {
      method: "POST",
      body: "{}"
    });
  });

  it("surfaces API errors instead of treating cancellation as successful", async () => {
    const api = vi.fn().mockRejectedValue(new Error("Order not found"));

    await expect(requestCancellation(api, { orderId: 999 })).rejects.toThrow("Order not found");
  });
});
