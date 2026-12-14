import { io, type Socket } from "socket.io-client";

import type { StreamEvent } from "./types";

const NAMES = ["start", "step", "jobs", "token", "citation", "interrupt", "done", "error"] as const;

let shared: Socket | null = null;

function endpoint(): string {
  if (typeof window === "undefined") return "http://127.0.0.1:8000";
  const configured = process.env.NEXT_PUBLIC_SOCKET_URL;
  if (configured) return configured;
  return `${window.location.protocol}//${window.location.hostname}:8000`;
}

function client(): Socket {
  if (shared) return shared;
  shared = io(endpoint(), { transports: ["websocket", "polling"], autoConnect: true });
  return shared;
}

export function liveStream(
  name: "chat" | "resume",
  payload: Record<string, unknown>,
  onEvent: (event: StreamEvent) => void,
): Promise<string | null> {
  return new Promise((resolve) => {
    const socket = client();
    let settled = false;
    const handlers: Record<string, (data?: Record<string, unknown>) => void> = {};

    function finish(message: string | null) {
      if (settled) return;
      settled = true;
      for (const eventName of NAMES) socket.off(eventName, handlers[eventName]);
      socket.off("connect", send);
      socket.off("connect_error", fail);
      resolve(message);
    }

    function send() {
      socket.emit(name, payload);
    }

    function fail() {
      onEvent({ event: "error", data: { code: "internal" } });
      finish(null);
    }

    for (const eventName of NAMES) {
      handlers[eventName] = (data) => {
        const body = data || {};
        onEvent({ event: eventName, data: body });
        if (eventName === "done" || eventName === "interrupt" || eventName === "error") finish(null);
      };
      socket.on(eventName, handlers[eventName]);
    }
    if (socket.connected) send();
    else {
      socket.once("connect", send);
      socket.once("connect_error", fail);
    }
  });
}
