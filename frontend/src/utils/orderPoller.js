import { isOrderTerminal } from "../schemas/orderSchema.js";

/**
 * Controlled polling helper for GET /orders/{orderId}.
 * Stops automatically when the order reaches a terminal state or on permanent 404.
 */
export function startOrderPolling({
  orderId,
  fetchOrder,
  onUpdate,
  onError,
  intervalMs = 3500,
  isTerminalFn = isOrderTerminal,
  setIntervalFn = globalThis.setInterval,
  clearIntervalFn = globalThis.clearInterval,
}) {
  let stopped = false;
  let inFlight = false;
  let timerId = null;

  function stop() {
    if (stopped) return;
    stopped = true;
    if (timerId !== null) {
      clearIntervalFn(timerId);
      timerId = null;
    }
  }

  async function pollOnce() {
    if (stopped || inFlight) return;
    inFlight = true;
    try {
      const order = await fetchOrder(orderId);
      if (stopped) return;
      onUpdate?.(order);
      if (isTerminalFn(order)) {
        stop();
      }
    } catch (error) {
      if (stopped) return;
      onError?.(error);
      if (error && error.status === 404) {
        stop();
      }
    } finally {
      inFlight = false;
    }
  }

  timerId = setIntervalFn(pollOnce, intervalMs);

  return {
    stop,
    pollOnce,
    isStopped: () => stopped,
  };
}
