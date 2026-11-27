import React, { useState, useEffect, useCallback, useRef } from "react";

/**
 * JobMonitor component for monitoring job polling
 */
function JobMonitor({ jobId, pollInterval = 1000 }) {
  const [jobStatus, setJobStatus] = useState("pending");
  const [jobDetails, setJobDetails] = useState(null);
  const [elapsedTime, setElapsedTime] = useState(0);
  const [polling, setPolling] = useState(false);
  const abortRef = useRef(null);

  const poll = async () => {
    try {
      const job = await api.job(jobId);
      
      // Stop polling if in error state
      if (job.status === "error") {
        setJobStatus("error");
        setJobDetails(job);
        return;
      }
      
      // Stop polling if completed successfully
      if (job.status === "done") {
        setJobStatus("done");
        setJobDetails(job);
        return;
      }
      
      // Calculate elapsed time
      const now = job.last_poll_time;
      const elapsed = Math.floor(now / 1000 - elapsedTime);
      setElapsedTime(elapsed);
    } catch (e) {
      console.error("Job polling error:", e);
    }
  };

  // Poll jobs periodically
  const pollJob = useCallback(() => {
    const interval = setInterval(async () => {
      try {
        const job = await api.job(jobId);
        
        if (job.status === "done") {
          setJobStatus("done");
          setJobDetails(job);
          setPolling(false);
        } else if (job.status === "error") {
          setJobStatus("error");
          setPolling(false);
        }
      } catch (e) {
        console.error("Polling error:", e);
      } finally {
        clearInterval(interval);
      }
    }, pollInterval);
    return () => {
      if (interval) clearInterval(interval);
      setPolling(false);
    };
  }, [jobId]);

  useEffect(() => {
    const abort = () => {
      const interval = setInterval(async () => {
        try {
          const job = await api.job(jobId);
          if (job.status === "done" || job.status === "error") {
            setPolling(false);
            setJobStatus(job.status);
            setJobDetails(job);
          } else {
            setJobStatus("polling");
            setJobDetails(job);
          }
        } catch (e) {
          setJobStatus("error");
        }
      }, pollInterval);
      return () => clearInterval(interval);
    };
    const interval = abort();
    return () => clearInterval(interval);
  }, [jobId, pollInterval]);

  return (
    <div className="job-monitor">
      <h2>Job Monitor</h2>
      <p>Job ID: {jobId}</p>
      <div className={`status ${jobStatus}`}>
        Status: {jobStatus}
      </div>
      <p>Last poll: {jobDetails?.last_poll_time || "—"}</p>
      <p>Elapsed time: {elapsedTime}ms</p>
      <pre>{JSON.stringify(jobDetails, null, 2)}</pre>
    </div>
  );
}

export default JobMonitor;
