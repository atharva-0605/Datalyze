import React, { useEffect, useState, useRef } from 'react';
import axios from 'axios';

interface CursorPos {
  x: number;
  y: number;
}

interface MultiplayerCanvasProps {
  workspaceId: number;
  userEmail: string;
  canEdit?: boolean;
  onSliderTick?: (growth: number, attrition: number) => void;
  growthRate: number;
  attritionRate: number;
}

const MAX_RECONNECT_ATTEMPTS = 4;

export const MultiplayerCanvas: React.FC<MultiplayerCanvasProps> = ({
  workspaceId,
  userEmail,
  canEdit = false,
  onSliderTick,
  growthRate,
  attritionRate,
}) => {
  const [peerCursors, setPeerCursors] = useState<Record<string, CursorPos>>({});
  const socketRef = useRef<WebSocket | null>(null);
  const onSliderTickRef = useRef(onSliderTick);

  useEffect(() => {
    onSliderTickRef.current = onSliderTick;
  }, [onSliderTick]);

  // Connect using a single-use short-lived ticket so JWTs never appear in WS URLs/logs
  useEffect(() => {
    const token = localStorage.getItem('token');
    if (!token || !workspaceId) return;

    let cancelled = false;
    let reconnectTimer: number | null = null;
    let attempts = 0;

    const connectWithTicket = async () => {
      if (cancelled) return;
      try {
        const res = await axios.post<{ ticket: string }>(
          '/api/v1/ws/ticket',
          null,
          { headers: { 'X-Workspace-ID': String(workspaceId) } },
        );
        if (cancelled) return;
        const ticket = res.data?.ticket;
        if (!ticket) return;

        const wsProtocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${wsProtocol}//${window.location.host}/api/v1/ws/canvas/${workspaceId}?ticket=${encodeURIComponent(ticket)}`;

        const socket = new WebSocket(wsUrl);
        socketRef.current = socket;

        socket.onopen = () => {
          attempts = 0;
        };

        socket.onmessage = (event) => {
          try {
            const message = JSON.parse(event.data);
            const { type, payload } = message || {};
            if (type === 'CURSOR_MOVE' && payload) {
              const { user_email: peerEmail, x_pos, y_pos } = payload;
              if (peerEmail && peerEmail !== userEmail) {
                setPeerCursors((prev) => ({
                  ...prev,
                  [peerEmail]: { x: x_pos, y: y_pos },
                }));
              }
            } else if (type === 'SLIDER_TICK' && payload && onSliderTickRef.current) {
              onSliderTickRef.current(payload.growthRate, payload.attritionRate);
            }
          } catch {
            // Ignore malformed socket payloads
          }
        };

        socket.onclose = (ev) => {
          setPeerCursors({});
          socketRef.current = null;
          // Do not reconnect on intentional close or auth/policy rejection (1008)
          if (cancelled || ev.code === 1000 || ev.code === 1008) return;
          if (attempts < MAX_RECONNECT_ATTEMPTS) {
            const delay = Math.min(15000, 1000 * 2 ** attempts);
            attempts += 1;
            reconnectTimer = window.setTimeout(connectWithTicket, delay);
          }
        };
      } catch {
        if (!cancelled && attempts < MAX_RECONNECT_ATTEMPTS) {
          const delay = Math.min(15000, 1000 * 2 ** attempts);
          attempts += 1;
          reconnectTimer = window.setTimeout(connectWithTicket, delay);
        }
      }
    };

    connectWithTicket();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (socketRef.current) {
        const s = socketRef.current;
        socketRef.current = null;
        s.close(1000);
      }
    };
  }, [workspaceId, userEmail]);

  useEffect(() => {
    let lastSent = 0;
    const handleMouseMove = (e: MouseEvent) => {
      const now = Date.now();
      if (now - lastSent < 80) return;
      lastSent = now;
      if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
        socketRef.current.send(
          JSON.stringify({
            type: 'CURSOR_MOVE',
            payload: { x_pos: e.clientX, y_pos: e.clientY },
          }),
        );
      }
    };
    window.addEventListener('mousemove', handleMouseMove);
    return () => window.removeEventListener('mousemove', handleMouseMove);
  }, []);

  useEffect(() => {
    if (!canEdit) return;
    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(
        JSON.stringify({
          type: 'SLIDER_TICK',
          payload: { growthRate, attritionRate },
        }),
      );
    }
  }, [canEdit, growthRate, attritionRate]);

  return (
    <div className="fixed inset-0 pointer-events-none z-50 overflow-hidden">
      {Object.entries(peerCursors).map(([email, pos]) => (
        <div
          key={email}
          className="absolute transition-all duration-75 ease-out"
          style={{ left: pos.x, top: pos.y }}
        >
          <svg className="h-5 w-5 text-[#059669] fill-current drop-shadow-md" viewBox="0 0 24 24">
            <path d="M4.5 3v15.5l4.5-4.5h6.5L4.5 3z" />
          </svg>
          <div className="bg-[#0F172A] text-white font-sans text-[10px] font-semibold px-1.5 py-0.5 rounded shadow-md mt-1 ml-3 whitespace-nowrap">
            {email.split('@')[0]}
          </div>
        </div>
      ))}
    </div>
  );
};
