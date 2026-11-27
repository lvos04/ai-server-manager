type AppBron = {
  eigenaar: { repo: string | null };
  image: { repository: string | null };
  image_historie?: { repository: string | null }[];
};

export function appMetProefeigenaar<T extends AppBron>(app: T): T {
  const proefpad = (pad: string | null, eigenaar: string) => pad ? `${eigenaar}/${pad.split("/").at(-1)}` : pad;
  const proefimage = <I extends { repository: string | null }>(image: I) => ({
    ...image, repository: proefpad(image.repository, "registry.example.invalid/proefteam"),
  });
  return {
    ...app,
    eigenaar: { ...app.eigenaar, repo: proefpad(app.eigenaar.repo, "proefteam") },
    image: proefimage(app.image),
    ...(app.image_historie && { image_historie: app.image_historie.map(proefimage) }),
  };
}
