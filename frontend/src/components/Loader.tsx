import { Center, Loader as MLoader } from "@mantine/core";

export function Loader({ fullScreen = false }: { fullScreen?: boolean }) {
  return (
    <Center h={fullScreen ? "100vh" : 200} data-testid="loader">
      <MLoader />
    </Center>
  );
}
