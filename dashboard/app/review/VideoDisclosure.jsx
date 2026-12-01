"use client";

import { useState } from "react";

export default function VideoDisclosure({ src, title }) {
  const [shown, setShown] = useState(false);

  return (
    <div className="video-disclosure">
      <button
        className="video-disclosure-toggle"
        type="button"
        aria-expanded={shown}
        onClick={() => setShown((value) => !value)}
      >
        {shown ? "Hide video" : "Show video"}
      </button>
      {shown && (
        <video className="queue-preview" controls playsInline preload="metadata" src={src}
          aria-label={`Preview video: ${title}`}>
          Your browser can't play this video.
        </video>
      )}
    </div>
  );
}
