import { useEffect, useRef } from "react";

/**
 * Modal dialog. The browser keeps the keyboard inside it and closes it with
 * Escape; the first button gets the focus, so put the safe choice first.
 */
export function Dialog({ title, children, onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} className="net-dialog" aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }}>
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}
