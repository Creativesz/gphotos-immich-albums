export const NAME = "GPhotos Immich Albums";

export function Brand() {
  return (
    <span className="brand">
      <img src="/icon.svg" alt="" width={36} height={36} />
      {NAME}
    </span>
  );
}
