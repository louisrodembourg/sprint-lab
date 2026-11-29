/** jsdom has no EventSource: a fake one that tests drive with `emit`. */
export class FakeEventSource {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSED = 2;
  static instances: FakeEventSource[] = [];
  readyState = 1;
  readonly listeners = new Map<string, ((e: MessageEvent<string>) => void)[]>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (e: MessageEvent<string>) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  get closed(): boolean {
    return this.readyState === FakeEventSource.CLOSED;
  }

  close(): void {
    this.readyState = FakeEventSource.CLOSED;
  }

  emit(type: string, data?: unknown): void {
    const event = new MessageEvent(type, { data: JSON.stringify(data ?? null) });
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }

  static open(url: string): FakeEventSource {
    const found = FakeEventSource.instances.filter((s) => s.url === url && !s.closed).at(-1);
    if (found === undefined) throw new Error(`no open EventSource on ${url}`);
    return found;
  }
}
