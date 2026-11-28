export async function requestCancellation(api, target) {
  const path = target.itemId
    ? `/orders/${target.orderId}/items/${target.itemId}/cancel`
    : `/orders/${target.orderId}/cancel`;
  const updatedOrder = await api(path, {
    method: "POST",
    body: JSON.stringify({})
  });

  if (target.itemId) {
    const updatedItem = updatedOrder.items?.find(item => item.id === target.itemId);
    if (updatedItem?.status !== "CANCELLED") {
      throw new Error("The server did not confirm that item cancellation was saved.");
    }
  } else if (updatedOrder.items?.some(item => ["PENDING", "PREPARING", "READY"].includes(item.status))) {
    throw new Error("The server did not confirm that the order was cancelled.");
  }

  return updatedOrder;
}
