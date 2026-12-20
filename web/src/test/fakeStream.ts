/** A server-sent-events response the test drives by hand: push chunks, end it, or break it. */
export class ControlledSse {
  private controller: ReadableStreamDefaultController<Uint8Array> | null = null;
  private isCancelled = false;
  private isEnded = false;
  private readonly encoder = new TextEncoder();

  /** True once the reader cancelled the body (an abort, or the reader giving up). */
  get cancelled(): boolean {
    return this.isCancelled;
  }

  response(status = 200): Response {
    const body = new ReadableStream<Uint8Array>({
      start: (controller) => {
        this.controller = controller;
      },
      cancel: () => {
        this.isCancelled = true;
      },
    });
    return new Response(body, { status, headers: { "Content-Type": "text/event-stream" } });
  }

  /** Bytes go out as given, so a test can split a multi-byte character across two chunks. */
  push(chunk: string | Uint8Array): void {
    this.whileOpen((c) => c.enqueue(typeof chunk === "string" ? this.encoder.encode(chunk) : chunk));
  }

  close(): void {
    this.whileOpen((c) => {
      this.isEnded = true;
      c.close();
    });
  }

  fail(): void {
    this.whileOpen((c) => {
      this.isEnded = true;
      c.error(new TypeError("network"));
    });
  }

  /** After a cancel, a close or a failure, a late call from the "server" must not throw: it has nowhere to go. */
  private whileOpen(act: (controller: ReadableStreamDefaultController<Uint8Array>) => void): void {
    if (this.isCancelled || this.isEnded || this.controller === null) return;
    act(this.controller);
  }
}
