import { CarFront, CircleCheckBig, Upload } from "lucide-react";

function UploadBox({ road, onDrop, onChange, file }) {
  const roadName = road.replace("road", "Road ");

  return (
    <div
      onDrop={(e) => onDrop(e, road)}
      onDragOver={(e) => e.preventDefault()}
      className="upload-card bg-white border border-[#DCE5DF] rounded-2xl p-8 shadow-sm transition"
    >
      <h3 className="text-2xl font-semibold text-[#173B2E] mb-2 flex items-center justify-center gap-2">
        <CarFront size={22} strokeWidth={2.2} /> {roadName}
      </h3>

      <p className="text-[#61756A] mb-6">Drag & drop a video file or browse your device.</p>

      <input
        type="file"
        accept="video/*"
        onChange={(e) => onChange(e, road)}
        id={`file-${road}`}
        className="hidden"
      />

      <label
        htmlFor={`file-${road}`}
        className="primary-action inline-flex items-center gap-2 px-6 py-2 cursor-pointer"
      >
        <Upload size={16} strokeWidth={2.2} /> Select Video
      </label>

      {file ? (
        <div className="mt-4 rounded-xl border border-emerald-400/20 bg-emerald-500/10 px-4 py-3 text-left">
          <p className="text-emerald-400 font-semibold flex items-center gap-2"><CircleCheckBig size={16} strokeWidth={2.3} /> {file.name}</p>
          <p className="text-xs text-[#61756A] mt-1">
            {(file.size / (1024 * 1024)).toFixed(2)} MB
          </p>
        </div>
      ) : (
        <p className="text-xs text-[#61756A] mt-4">Supports MP4, MOV, AVI, MKV, and WebM.</p>
      )}
    </div>
  );
}

export default UploadBox;