package camerapackage.api;

import java.util.List;

public interface CameraServiceClient {

    public List<String> getFrames() throws Exception;
}
