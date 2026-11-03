import { useEffect } from "react";

export default function ModalFeature({ isOpen, onClose, feature }) {
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (event) => {
      if (event.key === "Escape") onClose();
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen || !feature) return null;

  const FeatureIcon =
    typeof feature.icon === "function" ||
    (feature.icon &&
      typeof feature.icon === "object" &&
      (feature.icon.$$typeof === Symbol.for("react.forward_ref") ||
        feature.icon.$$typeof === Symbol.for("react.memo") ||
        feature.icon.$$typeof === Symbol.for("react.lazy")))
      ? feature.icon
      : null;

  return (
    <div className="modal fade show d-block" tabIndex="-1" role="dialog" aria-modal="true" aria-label={`${feature.title} details`}>
      <div className="modal-dialog modal-dialog-centered modal-lg" role="document">
        <div className="modal-content border shadow-sm" style={{ background: "var(--bg-card)", borderColor: "var(--border-color)" }}>
          <div className="modal-header border-0">
            <div className="d-flex align-items-center gap-3">
              <div className={`rounded-xl ${feature.accent} p-3 text-2xl`}>
                {FeatureIcon ? <FeatureIcon className="h-6 w-6 text-[#27845A]" strokeWidth={2.2} /> : null}
              </div>
              <div>
                <h5 className="modal-title text-[#173B2E] mb-0">{feature.title}</h5>
                <p className="small text-[#61756A] mb-0">{feature.tagline}</p>
              </div>
            </div>
            <button type="button" className="btn-close" aria-label="Close" onClick={onClose}></button>
          </div>
          <div className="modal-body py-3">
            <div className="rounded-xl border border-[#DCE5DF] bg-[#E8F2EC] p-4">
              <p className="mb-0 text-sm leading-6 text-[#172B24]">{feature.details}</p>
            </div>
          </div>
          <div className="modal-footer border-0">
            <button type="button" className="btn btn-outline-light" onClick={onClose}>Close</button>
          </div>
        </div>
      </div>
    </div>
  );
}
