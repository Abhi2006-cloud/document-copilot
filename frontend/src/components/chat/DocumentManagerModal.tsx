import React, { useState, useRef, useEffect, useCallback } from "react";
import {
  Upload,
  FileText,
  Trash2,
  X,
  AlertCircle,
  CheckCircle2,
  Clock,
  RefreshCw,
  HardDrive,
  FolderOpen,
} from "lucide-react";
import { useDocuments, useUploadDocument, useDeleteDocument } from "@/lib/queries";
import { useToast } from "@/components/ui/Toast";

interface DocumentManagerModalProps {
  isOpen: boolean;
  onClose: () => void;
  activeThreadId: string | null;
}

const ALLOWED_EXTENSIONS = [".txt", ".md", ".markdown", ".html", ".htm", ".csv", ".json"];
const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024; // 10 MB

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const DocumentManagerModal: React.FC<DocumentManagerModalProps> = ({
  isOpen,
  onClose,
  activeThreadId,
}) => {
  const { toast } = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const modalRef = useRef<HTMLDivElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);

  // Queries & Mutations
  const { data: documents = [], isLoading, refetch } = useDocuments(activeThreadId);
  const uploadMutation = useUploadDocument();
  const deleteMutation = useDeleteDocument();

  // Focus and Esc key trap
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const handleFileSelect = useCallback(
    async (file: File) => {
      // Validate file extension
      const ext = "." + file.name.split(".").pop()?.toLowerCase();
      if (!ALLOWED_EXTENSIONS.includes(ext)) {
        toast({
          message: `Unsupported file format. Please upload: ${ALLOWED_EXTENSIONS.join(", ")}`,
          type: "error",
        });
        return;
      }

      // Validate size
      if (file.size > MAX_FILE_SIZE_BYTES) {
        toast({
          message: `File exceeds 10 MB limit (${formatFileSize(file.size)}).`,
          type: "error",
        });
        return;
      }

      setIsUploading(true);
      try {
        await uploadMutation.mutateAsync({
          file,
          threadId: activeThreadId || undefined,
        });
        toast({
          message: `"${file.name}" uploaded and indexed successfully!`,
          type: "success",
        });
        refetch();
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Failed to upload document.";
        toast({
          message: `Upload error: ${msg}`,
          type: "error",
        });
      } finally {
        setIsUploading(false);
        if (fileInputRef.current) {
          fileInputRef.current.value = "";
        }
      }
    },
    [uploadMutation, activeThreadId, toast, refetch]
  );

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragging(false);
      const files = e.dataTransfer.files;
      if (files && files.length > 0) {
        handleFileSelect(files[0]);
      }
    },
    [handleFileSelect]
  );

  const handleDelete = useCallback(
    async (documentId: string, filename: string) => {
      if (!confirm(`Delete "${filename}" and all its indexed chunks?`)) return;

      try {
        await deleteMutation.mutateAsync(documentId);
        toast({
          message: `Document "${filename}" deleted.`,
          type: "success",
        });
        refetch();
      } catch (err: unknown) {
        const msg = err instanceof Error ? err.message : "Failed to delete document.";
        toast({
          message: `Delete error: ${msg}`,
          type: "error",
        });
      }
    },
    [deleteMutation, toast, refetch]
  );

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6 bg-surface-950/80 backdrop-blur-sm animate-in fade-in duration-150"
      role="dialog"
      aria-modal="true"
      aria-labelledby="document-manager-title"
    >
      <div
        ref={modalRef}
        className="relative w-full max-w-2xl bg-surface-900 border border-surface-800 rounded-xl shadow-2xl flex flex-col max-h-[90vh] overflow-hidden"
      >
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-surface-800">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
              <FolderOpen className="w-5 h-5" />
            </div>
            <div>
              <h2 id="document-manager-title" className="text-base font-semibold text-white">
                Research Documents
              </h2>
              <p className="text-xs text-slate-400">
                Upload private filings, reports, or notes for grounded retrieval in chat.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg flex items-center justify-center text-slate-400 hover:text-white hover:bg-surface-800 transition cursor-pointer"
            aria-label="Close document manager"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Content Body */}
        <div className="p-6 flex flex-col gap-6 overflow-y-auto">
          {/* Drag & Drop Upload Zone */}
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
            className={`border-2 border-dashed rounded-xl p-6 text-center flex flex-col items-center justify-center gap-2 cursor-pointer transition ${
              isDragging
                ? "border-accent bg-accent/5 text-white"
                : "border-surface-700 hover:border-slate-500 bg-surface-950/40 text-slate-300"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              className="hidden"
              accept=".txt,.md,.markdown,.html,.htm,.csv,.json"
              onChange={(e) => {
                const files = e.target.files;
                if (files && files.length > 0) {
                  handleFileSelect(files[0]);
                }
              }}
            />

            <div className="w-12 h-12 rounded-full bg-surface-800 flex items-center justify-center text-slate-400 mb-1">
              {isUploading ? (
                <RefreshCw className="w-6 h-6 animate-spin text-accent" />
              ) : (
                <Upload className="w-6 h-6" />
              )}
            </div>

            <div className="text-sm font-medium">
              {isUploading ? (
                <span className="text-accent">Uploading & chunking document...</span>
              ) : (
                <span>
                  Click to upload or drag & drop a file here
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400">
              Supported: TXT, Markdown, HTML, CSV, JSON (up to 10 MB)
            </p>
          </div>

          {/* Document List Section */}
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between text-xs font-semibold text-slate-400 uppercase tracking-wider">
              <span>Your Uploaded Documents ({documents.length})</span>
              <button
                type="button"
                onClick={() => refetch()}
                className="flex items-center gap-1 hover:text-white transition cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Refresh</span>
              </button>
            </div>

            {isLoading ? (
              <div className="flex items-center justify-center py-8 text-slate-500 text-xs gap-2">
                <RefreshCw className="w-4 h-4 animate-spin" />
                <span>Loading documents...</span>
              </div>
            ) : documents.length === 0 ? (
              <div className="border border-surface-800 rounded-lg p-6 text-center text-slate-500 flex flex-col items-center gap-2">
                <HardDrive className="w-8 h-8 stroke-1 text-slate-600" />
                <p className="text-sm">No custom documents uploaded yet.</p>
                <p className="text-xs text-slate-500 max-w-sm">
                  The agent currently searches the SEC reference corpus. Upload your own documents to include them in grounding.
                </p>
              </div>
            ) : (
              <div className="flex flex-col gap-2 max-h-60 overflow-y-auto pr-1">
                {documents.map((doc) => (
                  <div
                    key={doc.id}
                    className="flex items-center justify-between p-3 rounded-lg bg-surface-950/60 border border-surface-800 hover:border-surface-700 transition"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <FileText className="w-4 h-4 text-accent shrink-0" />
                      <div className="flex flex-col min-w-0">
                        <span className="text-xs font-medium text-slate-200 truncate">
                          {doc.filename}
                        </span>
                        <div className="flex items-center gap-2 text-[10px] text-slate-400">
                          <span>{formatFileSize(doc.file_size_bytes)}</span>
                          <span>•</span>
                          <span>{doc.chunk_count} passages</span>
                          <span>•</span>
                          <span>{new Date(doc.created_at).toLocaleDateString()}</span>
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-3 shrink-0">
                      {/* Status badge */}
                      {doc.status === "ready" && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-950/80 text-emerald-400 border border-emerald-800/40">
                          <CheckCircle2 className="w-3 h-3" />
                          <span>Indexed</span>
                        </span>
                      )}
                      {doc.status === "processing" && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-amber-950/80 text-amber-400 border border-amber-800/40 animate-pulse">
                          <Clock className="w-3 h-3" />
                          <span>Processing</span>
                        </span>
                      )}
                      {doc.status === "failed" && (
                        <span
                          title={doc.error_message || "Ingestion error"}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-rose-950/80 text-rose-400 border border-rose-800/40"
                        >
                          <AlertCircle className="w-3 h-3" />
                          <span>Failed</span>
                        </span>
                      )}

                      {/* Delete button */}
                      <button
                        type="button"
                        onClick={() => handleDelete(doc.id, doc.filename)}
                        className="p-1.5 rounded-md text-slate-400 hover:text-rose-400 hover:bg-surface-800 transition cursor-pointer"
                        aria-label={`Delete ${doc.filename}`}
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3 bg-surface-950/50 border-t border-surface-800 flex items-center justify-between text-xs text-slate-400">
          <span>Documents are private to your account and protected by RLS.</span>
          <button
            type="button"
            onClick={onClose}
            className="px-3 py-1.5 rounded-lg bg-surface-800 hover:bg-surface-700 text-white font-medium transition cursor-pointer"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
