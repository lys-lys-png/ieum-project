# -*- mode: ruby -*-
# vi: set ft=ruby

Vagrant.configure("2") do |config|

  config.vm.define "safedesk" do |cfg|

    cfg.vm.box = "bento/ubuntu-24.04"

    cfg.vm.hostname = "ieum"

    cfg.vm.provider "virtualbox" do |vb|
      vb.name = "ieum"
      vb.cpus = ENV.fetch("SAFE_VM_CPUS", "4").to_i
      vb.memory = ENV.fetch("SAFE_VM_RAM", "8192").to_i
      vb.gui = false
    end

    cfg.vm.network "forwarded_port",
      guest: 22,
      host: 22022,
      host_ip: "127.0.0.1",
      auto_correct: true,
      id: "ssh"

    cfg.vm.synced_folder ".", "/vagrant", disabled: true

    cfg.vm.provision "shell",
      path: "scripts/bootstrap.sh",
      privileged: true

    cfg.vm.provision "shell",
      path: "scripts/install-docker.sh",
      privileged: true

    cfg.vm.provision "shell",
      path: "scripts/install-minikube.sh",
      privileged: true

  end
end


