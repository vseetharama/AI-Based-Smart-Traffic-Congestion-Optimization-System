// Upload.jsx → VIDEO INPUT PAGE

import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Upload as UploadIcon, CircleCheckBig, TriangleAlert, CircleX } from "lucide-react";
import Layout from "../components/Layout";
import UploadBox from "../components/UploadBox";
import StatusBanner from "../components/StatusBanner";
import { uploadVideo } from "../api/trafficApi";

const SUPPORTED_EXTENSIONS = [".mp4", ".mov", ".avi", ".mkv", ".webm"];

function validateFile(file) {
  if (!file) {
    return "Please select a video file before uploading.";
  }

  if (file.size <= 0) {
    return "The selected file is empty.";
  }

  const extension = file.name.toLowerCase().slice(file.name.lastIndexOf("."));
  const isVideoMime = file.type.startsWith("video/");
  const isSupportedExtension = SUPPORTED_EXTENSIONS.includes(extension);

  if (!isVideoMime && !isSupportedExtension) {
    return "Please choose a supported video format: MP4, MOV, AVI, MKV, or WebM.";
  }

  return null;
}

function Upload() {
  const [videos, setVideos] = useState({});
  const [processing, setProcessing] = useState(false);
  const [processingState, setProcessingState] = useState("idle");
  const [status, setStatus] = useState(null);
  const processingRef = useRef(false);
  const navigate = useNavigate();

  const handleDrop = (e, road) => {
    e.preventDefault();
    const file = e.dataTransfer.files[0];
    const validationError = validateFile(file);

    if (validationError) {
      setStatus({ type: "error", title: "Unsupported file", message: validationError });
      return;
    }

    setVideos((prev) => ({ ...prev, [road]: file }));
    setStatus({
      type: "info",
      title: "Video ready",
      message: `${file.name} has been added to ${road.toUpperCase()}.`,
    });
  };

  const handleChange = (e, road) => {
    const file = e.target.files[0];
    const validationError = validateFile(file);

    if (validationError) {
      setStatus({ type: "error", title: "Unsupported file", message: validationError });
      e.target.value = "";
      return;
    }

    setVideos((prev) => ({ ...prev, [road]: file }));
    setStatus({
      type: "info",
      title: "Video ready",
      message: `${file.name} has been added to ${road.toUpperCase()}.`,
    });
  };

  const handleUpload = async () => {
    if (processingRef.current) {
      return;
    }

    const selectedVideos = Object.entries(videos).filter(([, file]) => file);

    if (selectedVideos.length === 0) {
      setStatus({ type: "error", title: "No video selected", message: "Please add at least one video before processing." });
      return;
    }

    const invalidSelection = selectedVideos.find(([, file]) => validateFile(file));
    if (invalidSelection) {
      setStatus({ type: "error", title: "Invalid selection", message: "One or more selected files are not supported. Please review the uploads and try again." });
      return;
    }

    processingRef.current = true;
    setProcessing(true);
    setProcessingState("processing");

    try {
      setStatus({
        type: "info",
        title: "Processing videos",
        message: "Your files are being processed. This may take a moment.",
      });

      const formData = new FormData();
      selectedVideos.forEach(([road, file]) => formData.append(road, file));

      const data = await uploadVideo(formData);
      console.log("Upload successful:", data);
      setVideos({});
      setStatus({
        type: "success",
        title: "Upload successful",
        message: "The traffic videos were processed successfully. You can review the live dashboard now.",
      });
      setProcessingState("success");
    } catch (error) {
      console.error("Upload error:", error);
      setStatus({
        type: "error",
        title: "Upload failed",
        message: error.message || "The upload could not be completed. Please try again.",
      });
      setProcessingState("error");
    } finally {
      processingRef.current = false;
      setProcessing(false);
    }
  };

  return (
    <Layout>
      <div className="page-upload page-content max-w-5xl mx-auto px-6 py-8 text-center relative">
        <h1 className="page-heading text-4xl font-bold mb-3 inline-flex items-center justify-center gap-3">
          <UploadIcon className="h-9 w-9 text-[#27845A]" strokeWidth={2.2} />
          <span>Upload Traffic Videos</span>
        </h1>
        <p className="text-[#61756A] text-lg mb-6">
          Upload road footage for AI-based traffic analysis and optimization.
        </p>
        <p className="text-sm text-[#61756A] mb-8">
          Supported formats: MP4, MOV, AVI, MKV, and WebM.
        </p>

        {status && <StatusBanner type={status.type} title={status.title} message={status.message} />}

        <div className="grid md:grid-cols-2 gap-8 mt-8">
          {["road1", "road2", "road3", "road4"].map((road) => (
            <UploadBox
              key={road}
              road={road}
              onDrop={handleDrop}
              onChange={handleChange}
              file={videos[road]}
            />
          ))}
        </div>

        <div className="mt-12 flex flex-wrap justify-center gap-3">
          <button
            onClick={handleUpload}
            disabled={processing}
            className="primary-action px-8 py-3 disabled:opacity-50 disabled:cursor-not-allowed inline-flex items-center gap-2"
          >
            {processing ? (
              <>
                <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-white/50 border-t-white" />
                <span>Processing...</span>
              </>
            ) : (
              "Process Traffic Data"
            )}
          </button>

          <button
            onClick={() => navigate("/dashboard")}
            className="secondary-action px-8 py-3"
          >
            View Live Dashboard
          </button>

          <button
            onClick={() => navigate("/analytics")}
            className="secondary-action px-8 py-3"
          >
            View Analytics
          </button>
        </div>

        <div className="mt-4 min-h-6 text-sm font-medium">
          {processingState === "processing" && (
            <p className="flex items-center justify-center gap-2 text-amber-400">
              <TriangleAlert className="h-4 w-4" strokeWidth={2.2} />
              <span>Processing uploaded videos... Please wait.</span>
            </p>
          )}
          {processingState === "success" && (
            <p className="flex items-center justify-center gap-2 text-emerald-400">
              <CircleCheckBig className="h-4 w-4" strokeWidth={2.2} />
              <span>Traffic processing completed successfully.</span>
            </p>
          )}
          {processingState === "error" && (
            <p className="flex items-center justify-center gap-2 text-rose-400">
              <CircleX className="h-4 w-4" strokeWidth={2.2} />
              <span>Processing failed. Please try again.</span>
            </p>
          )}
        </div>
      </div>
    </Layout>
  );
}

export default Upload;