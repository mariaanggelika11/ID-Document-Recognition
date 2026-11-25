# Design system

Clearline uses a light enterprise workspace: navy text, indigo primary actions, neutral surfaces, restrained teal accents and amber review messaging. The implementation source of truth is `frontend/app/globals.css` and Tailwind configuration. System fonts avoid loading third-party assets during identity processing.

Reusable components: icon, camera capture, image preview, field groups and workspace state. Buttons expose disabled/busy states; selected image has direct replace/remove/retake actions. Inputs have explicit labels, helper text and error associations. Status is communicated in words as well as color. Keyboard focus remains visible; reduced-motion preferences disable nonessential animation.

Native semantic controls keep the dependency footprint small. Tooltip-equivalent button titles and accessible names explain image tools. Avoid claiming WCAG certification from implementation alone; manual keyboard, contrast and screen-reader audit remains a release check.
