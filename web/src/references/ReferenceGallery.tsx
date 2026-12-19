import type { Reference } from "../api/types";
import "./ReferenceGallery.css";

export interface ReferenceGalleryProps {
  references: Reference[];
  onPick: (reference: Reference) => void;
  onStartBlank: () => void;
}

/** The render from the API, or a blank frame when the reference has none (never a broken image). */
function ReferenceArt({ imageUrl }: { imageUrl: string | null }) {
  if (imageUrl === null) return <span className="ref-art ref-art-empty" aria-hidden="true" />;
  return (
    <span className="ref-art">
      {/* The card's name is its accessible name; the render is decoration. */}
      <img src={imageUrl} alt="" loading="lazy" />
    </span>
  );
}

/** The reference designs as picture cards, plus "Start from defaults". Cards show names only, no numbers. */
export function ReferenceGallery({ references, onPick, onStartBlank }: ReferenceGalleryProps) {
  return (
    <ul className="ref-gallery" aria-label="Reference designs">
      {references.map((reference) => (
        <li key={reference.id}>
          <button type="button" className="ref-card" onClick={() => onPick(reference)}>
            <span className="ref-name">{reference.name}</span>
            <ReferenceArt imageUrl={reference.image_url} />
          </button>
        </li>
      ))}
      <li>
        <button type="button" className="ref-card ref-card-blank" onClick={onStartBlank}>
          <span className="ref-name">Start from defaults</span>
          <span className="ref-art" aria-hidden="true">
            +
          </span>
        </button>
      </li>
    </ul>
  );
}
