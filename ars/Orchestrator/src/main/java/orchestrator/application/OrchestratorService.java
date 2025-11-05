package orchestrator.application;

import camerapackage.api.CameraServiceClient;
import com.fasterxml.jackson.databind.ObjectMapper;
import mlpackage.api.MLServiceClient;
import org.springframework.stereotype.Service;
import publisherpackage.PublishingServiceClient;

import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

@Service
public class OrchestratorService {

    private static final Logger logger = LoggerFactory.getLogger(OrchestratorService.class);

    private final CameraServiceClient cameraClient;
    private final MLServiceClient mlClient;
    private final PublishingServiceClient publishingClient;
    private final ObjectMapper objectMapper = new ObjectMapper();

    public OrchestratorService(CameraServiceClient cameraClient,
                               MLServiceClient mlClient,
                               PublishingServiceClient publishingClient) {
        this.cameraClient = cameraClient;
        this.mlClient = mlClient;
        this.publishingClient = publishingClient;
    }

    /**
     * This method is called when ambiguity is detected by the AmbiguityDetection module via HTTP POST request
     * It triggers the ambiguity resolution process
     *
     * @param json_events JSON string containing the ambiguous events
     */
    public void resolveAmbiguityAndPublishEvent(String json_events) {
        try {
            // trigger the camera
            List<String> image_paths = cameraClient.getFrames();
            // forward images to the ML module for analysis
            String mlOutput = mlClient.analyzeFrames(image_paths);
            String resolved = objectMapper.readTree(mlOutput).get("resolved_ambiguity").toString();

            if (mlOutput != null) {
                switch (resolved) {
                    case "true":
                        logger.info("Ambiguity resolved by ML module.");
                        String activity = objectMapper.readTree(mlOutput).get("activity").toString();
                        publishingClient.publishResolvedAmbiguousEvent(activity, json_events);
                        break;
                    case "false":
                        logger.info("Ambiguity NOT resolved by ML module.");
                        publishingClient.publishUnresolvedAmbiguousEvents(json_events);
                        break;
                }
            } else {
                logger.error("ML output is null, cannot resolve ambiguity.");
                publishingClient.publishUnresolvedAmbiguousEvents(json_events);
            }
        } catch (Exception e) {
            logger.error("Error while resolving ambiguity: " + e.getMessage());
            publishingClient.publishUnresolvedAmbiguousEvents(json_events);
            e.printStackTrace();
        }
    }

    /**
     * This method is called when ambiguity isn't detected by the AmbiguityDetection module
     * It publishes the unambiguous event to the MQTT broker
     *
     * @param jsonEvent JSON string containing the unambiguous event
     */
    public void publishUnambiguousEvent(String jsonEvent) {
        try {
            publishingClient.publishUnambiguousEvent(jsonEvent);
        } catch (Exception e) {
            e.printStackTrace();
        }
    }

}
