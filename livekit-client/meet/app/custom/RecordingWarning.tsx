'use client';

import { useEffect, useState } from 'react';

export function RecordingWarning() {
  const [acknowledged, setAcknowledged] = useState(false);

  if (acknowledged) return null;

  return (
    <div style={{
      position: 'fixed',
      top: 0,
      left: 0,
      right: 0,
      bottom: 0,
      backgroundColor: 'rgba(0, 0, 0, 0.9)',
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      zIndex: 9999,
    }}>
      <div style={{
        backgroundColor: 'white',
        padding: '32px',
        borderRadius: '8px',
        maxWidth: '500px',
        textAlign: 'center',
      }}>
        <div style={{ fontSize: '48px', marginBottom: '16px' }}>🔴</div>
        <h2 style={{ marginBottom: '16px', color: '#000' }}>This Interview is Being Recorded</h2>
        <p style={{ marginBottom: '24px', color: '#666', lineHeight: '1.6' }}>
          This session will be recorded for evaluation purposes. 
          Please ensure your camera is turned on before proceeding.
        </p>
        <button
          onClick={() => setAcknowledged(true)}
          style={{
            backgroundColor: '#2563eb',
            color: 'white',
            padding: '12px 32px',
            border: 'none',
            borderRadius: '6px',
            fontSize: '16px',
            cursor: 'pointer',
            fontWeight: '600',
          }}
        >
          I Understand & Agree
        </button>
      </div>
    </div>
  );
}
